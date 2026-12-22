"""Stack-based execution engine for Kestrel bytecode.

The VM runs one explicit frame per function activation.  Each instruction has
a documented stack effect in ``docs/SPEC.md`` section 3; exceptions are
unwound through per-frame ``TRY`` handler records.  User-level exceptions
(``VelaException`` and subclasses) may be caught by ``TRY``; internal errors
(``VMError``, ``GeneratorProtocolError``) are never catchable.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from types import MappingProxyType

from .bytecode import Function, Instruction, Program
from .errors import VelaException, VMError

MAX_CALL_DEPTH = 256


class _Return(BaseException):
    """Internal control-flow signal used to unwind one function call."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        super().__init__()
        self.value = value


class _Suspend(BaseException):
    """Internal control-flow signal raised by ``YIELD`` / ``YIELD_FROM``.

    It unwinds the Python-level execution of one generator resume and is caught
    by ``Generator._resume``, which turns it into the value yielded to the
    caller.  It never escapes the generator runtime.
    """

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        super().__init__()
        self.value = value


@dataclass
class _Frame:
    """Mutable execution state of one function activation."""

    function: Function
    locals: list[object]
    stack: list[object] = field(default_factory=list)
    pc: int = 0
    handlers: list[tuple[int, int]] = field(default_factory=list)
    active_exc: BaseException | None = None


# ---------------------------------------------------------------------------
# value helpers
# ---------------------------------------------------------------------------


def _is_int(value: object) -> bool:
    """True for Kestrel integers (booleans are a distinct type)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _type_name(value: object) -> str:
    """Human-readable Kestrel type name used in error messages."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    return type(value).__name__


def _truthy(value: object) -> bool:
    """Kestrel truthiness: false, none, 0, '' and [] are falsy."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, (str, list)):
        return len(value) > 0
    return True


def _equal(left: object, right: object) -> bool:
    """Strict Kestrel equality: scalars by value with exact types, lists by identity."""
    if left is None or right is None:
        return left is right
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if _is_int(left) or _is_int(right):
        return _is_int(left) and _is_int(right) and left == right
    if isinstance(left, str) or isinstance(right, str):
        return isinstance(left, str) and isinstance(right, str) and left == right
    return left is right


def _pop(frame: _Frame, mnemonic: str) -> object:
    """Pop one operand or raise a descriptive ``VMError``."""
    if not frame.stack:
        raise VMError(f"{mnemonic}: operand stack underflow")
    return frame.stack.pop()


def _pop_int(frame: _Frame, mnemonic: str) -> int:
    """Pop an integer operand."""
    value = _pop(frame, mnemonic)
    if not _is_int(value):
        raise VMError(f"{mnemonic}: expected an integer, got {_type_name(value)}")
    return value


def _pop_list(frame: _Frame, mnemonic: str) -> list[object]:
    """Pop a list operand."""
    value = _pop(frame, mnemonic)
    if not isinstance(value, list):
        raise VMError(f"{mnemonic}: expected a list, got {_type_name(value)}")
    return value


def _deliver(frame: _Frame, exc: BaseException) -> bool:
    """Deliver ``exc`` to the innermost ``TRY`` handler of ``frame``.

    Returns ``True`` when a handler took over (the frame's stack is truncated
    to the depth recorded by the matching ``TRY`` and the payload is pushed),
    or ``False`` when the exception must keep unwinding.
    """
    if not frame.handlers:
        return False
    handler_pc, stack_depth = frame.handlers.pop()
    del frame.stack[stack_depth:]
    payload = exc.value if isinstance(exc, VelaException) else exc
    frame.stack.append(payload)
    frame.active_exc = exc
    frame.pc = handler_pc
    return True


# ---------------------------------------------------------------------------
# instruction implementations
# ---------------------------------------------------------------------------


def _op_pop(vm: VM, frame: _Frame, insn: Instruction) -> None:
    _pop(frame, "POP")


def _op_dup(vm: VM, frame: _Frame, insn: Instruction) -> None:
    if not frame.stack:
        raise VMError("DUP: operand stack underflow")
    frame.stack.append(frame.stack[-1])


def _op_const(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.stack.append(insn.arg)


def _op_load_local(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.stack.append(frame.locals[insn.arg])


def _op_store_local(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.locals[insn.arg] = _pop(frame, "STORE_LOCAL")


def _op_list(vm: VM, frame: _Frame, insn: Instruction) -> None:
    count = int(insn.arg or 0)
    if len(frame.stack) < count:
        raise VMError("LIST: operand stack underflow")
    if count:
        items = frame.stack[-count:]
        del frame.stack[-count:]
    else:
        items = []
    frame.stack.append(list(items))


def _op_len(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.stack.append(len(_pop_list(frame, "LEN")))


def _op_get(vm: VM, frame: _Frame, insn: Instruction) -> None:
    index = _pop_int(frame, "GET")
    target = _pop_list(frame, "GET")
    if index < 0 or index >= len(target):
        raise VMError(
            f"GET: index {index} is out of range for a list of length {len(target)}"
        )
    frame.stack.append(target[index])


def _op_set(vm: VM, frame: _Frame, insn: Instruction) -> None:
    value = _pop(frame, "SET")
    index = _pop_int(frame, "SET")
    target = _pop_list(frame, "SET")
    if index < 0 or index >= len(target):
        raise VMError(
            f"SET: index {index} is out of range for a list of length {len(target)}"
        )
    target[index] = value


def _op_append(vm: VM, frame: _Frame, insn: Instruction) -> None:
    value = _pop(frame, "APPEND")
    target = _pop_list(frame, "APPEND")
    target.append(value)


def _op_add(vm: VM, frame: _Frame, insn: Instruction) -> None:
    right = _pop(frame, "ADD")
    left = _pop(frame, "ADD")
    if _is_int(left) and _is_int(right):
        frame.stack.append(left + right)
        return
    if isinstance(left, str) and isinstance(right, str):
        frame.stack.append(left + right)
        return
    raise VMError(
        f"ADD: unsupported operand types {_type_name(left)} and {_type_name(right)}"
    )


def _arithmetic(frame: _Frame, mnemonic: str, left: object, right: object) -> int:
    if not (_is_int(left) and _is_int(right)):
        raise VMError(
            f"{mnemonic}: expected two integers, got {_type_name(left)} and {_type_name(right)}"
        )
    return int(left)


def _op_sub(vm: VM, frame: _Frame, insn: Instruction) -> None:
    right = _pop(frame, "SUB")
    left = _pop(frame, "SUB")
    a = _arithmetic(frame, "SUB", left, right)
    frame.stack.append(a - int(right))


def _op_mul(vm: VM, frame: _Frame, insn: Instruction) -> None:
    right = _pop(frame, "MUL")
    left = _pop(frame, "MUL")
    a = _arithmetic(frame, "MUL", left, right)
    frame.stack.append(a * int(right))


def _op_neg(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.stack.append(-_pop_int(frame, "NEG"))


def _op_lt(vm: VM, frame: _Frame, insn: Instruction) -> None:
    right = _pop_int(frame, "LT")
    left = _pop_int(frame, "LT")
    frame.stack.append(left < right)


def _op_le(vm: VM, frame: _Frame, insn: Instruction) -> None:
    right = _pop_int(frame, "LE")
    left = _pop_int(frame, "LE")
    frame.stack.append(left <= right)


def _op_eq(vm: VM, frame: _Frame, insn: Instruction) -> None:
    right = _pop(frame, "EQ")
    left = _pop(frame, "EQ")
    frame.stack.append(_equal(left, right))


def _op_not(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.stack.append(not _truthy(_pop(frame, "NOT")))


def _op_jmp(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.pc = int(insn.arg or 0)


def _op_jz(vm: VM, frame: _Frame, insn: Instruction) -> None:
    if not _truthy(_pop(frame, "JZ")):
        frame.pc = int(insn.arg or 0)


def _op_jnz(vm: VM, frame: _Frame, insn: Instruction) -> None:
    if _truthy(_pop(frame, "JNZ")):
        frame.pc = int(insn.arg or 0)


def _op_call(vm: VM, frame: _Frame, insn: Instruction) -> None:
    argc = int(insn.arg2 or 0)
    if len(frame.stack) < argc:
        raise VMError("CALL: operand stack underflow")
    args = frame.stack[-argc:] if argc else []
    if argc:
        del frame.stack[-argc:]
    target = vm.program.functions[str(insn.arg)]
    if target.is_generator:
        frame.stack.append(vm._make_generator(target, list(args)))
    else:
        frame.stack.append(vm._invoke(target, list(args)))


def _op_return(vm: VM, frame: _Frame, insn: Instruction) -> None:
    raise _Return(_pop(frame, "RETURN"))


def _op_try(vm: VM, frame: _Frame, insn: Instruction) -> None:
    frame.handlers.append((int(insn.arg or 0), len(frame.stack)))


def _op_end_try(vm: VM, frame: _Frame, insn: Instruction) -> None:
    if not frame.handlers:
        raise VMError("END_TRY without a matching TRY")
    frame.handlers.pop()


def _op_throw(vm: VM, frame: _Frame, insn: Instruction) -> None:
    raise VelaException(_pop(frame, "THROW"))


def _op_reraise(vm: VM, frame: _Frame, insn: Instruction) -> None:
    if frame.active_exc is None:
        raise VMError("RERAISE: no exception is currently being handled in this frame")
    raise frame.active_exc


def _op_yield(vm: VM, frame: _Frame, insn: Instruction) -> None:
    """Suspend the current generator, yielding the top operand."""
    value = _pop(frame, "YIELD")
    raise _Suspend(value)


def _op_yield_from(vm: VM, frame: _Frame, insn: Instruction) -> None:
    """Delegate to the generator or list on top of the stack."""
    target = _pop(frame, "YIELD_FROM")
    owner = getattr(frame, "owner", None)
    if owner is None:
        raise VMError("YIELD_FROM is only valid inside a generator function")
    owner._begin_delegation(frame, target)


_DISPATCH = MappingProxyType(
    {
        "POP": _op_pop,
        "DUP": _op_dup,
        "CONST": _op_const,
        "LOAD_LOCAL": _op_load_local,
        "STORE_LOCAL": _op_store_local,
        "LIST": _op_list,
        "LEN": _op_len,
        "GET": _op_get,
        "SET": _op_set,
        "APPEND": _op_append,
        "ADD": _op_add,
        "SUB": _op_sub,
        "MUL": _op_mul,
        "NEG": _op_neg,
        "LT": _op_lt,
        "LE": _op_le,
        "EQ": _op_eq,
        "NOT": _op_not,
        "JMP": _op_jmp,
        "JZ": _op_jz,
        "JNZ": _op_jnz,
        "CALL": _op_call,
        "RETURN": _op_return,
        "TRY": _op_try,
        "END_TRY": _op_end_try,
        "THROW": _op_throw,
        "RERAISE": _op_reraise,
        "YIELD": _op_yield,
        "YIELD_FROM": _op_yield_from,
    }
)


# ---------------------------------------------------------------------------
# the VM
# ---------------------------------------------------------------------------


class VM:
    """Executes a compiled ``Program``.

    ``vm.call(name, args)`` runs a top-level Kestrel function.  Regular
    functions return their result; generator functions (functions that contain
    ``YIELD`` or ``YIELD_FROM``) return a generator object once the generator
    runtime is implemented.
    """

    def __init__(self, program: Program) -> None:
        if not isinstance(program, Program):
            raise TypeError("VM expects a Program instance")
        self.program = program
        self._depth = 0

    def call(self, name: str, args: Sequence[object] = ()) -> object:
        """Call the Kestrel function ``name`` with ``args`` and return its result.

        Raises:
            VMError: if the function is unknown, the argument count is wrong,
                the program performs an invalid operation, or the call depth
                limit is exceeded.
            VelaException: if the function lets a user-level exception escape.
        """
        function = self.program.functions.get(name)
        if function is None:
            raise VMError(f"unknown function: {name!r}")
        arg_list = list(args)
        if len(arg_list) != function.arity:
            raise VMError(
                f"function {name!r} expects {function.arity} argument(s), got {len(arg_list)}"
            )
        if function.is_generator:
            return self._make_generator(function, arg_list)
        return self._invoke(function, arg_list)

    def _make_generator(self, function: Function, args: list[object]) -> object:
        """Create a lazy generator object for a generator function."""
        from .generator import Generator

        return Generator(self, function, args)

    def _invoke(self, function: Function, args: list[object]) -> object:
        """Execute a regular function in a fresh frame."""
        if self._depth >= MAX_CALL_DEPTH:
            raise VMError(f"maximum call depth of {MAX_CALL_DEPTH} exceeded")
        self._depth += 1
        try:
            locals_ = list(args) + [None] * (function.nlocals - len(args))
            frame = _Frame(function=function, locals=locals_)
            return self._execute(frame)
        finally:
            self._depth -= 1

    def _execute(self, frame: _Frame) -> object:
        """Run ``frame`` until it returns; suspends and exceptions propagate."""
        code = frame.function.code
        while True:
            if frame.pc >= len(code):
                raise VMError("instruction pointer ran past the end of the function")
            insn = code[frame.pc]
            frame.pc += 1
            handler = _DISPATCH.get(insn.op)
            if handler is None:
                raise VMError(f"unknown opcode {insn.op!r}")
            try:
                handler(self, frame, insn)
            except _Return as result:
                return result.value
            except VelaException as exc:
                if not _deliver(frame, exc):
                    raise


__all__ = ["MAX_CALL_DEPTH", "VM"]
