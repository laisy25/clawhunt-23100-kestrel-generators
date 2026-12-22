"""Textual assembler for Kestrel bytecode.

The accepted syntax is documented in ``docs/SPEC.md`` section 2.  In short::

    # comments run from '#' or ';' to end of line
    .func counter 1 2        ; name, arity, number of local slots
    loop:
        LOAD_LOCAL 0
        YIELD
    ...
        RETURN

The assembler validates operands, local slots, jump targets and call
signatures up front, so a successfully assembled ``Program`` can only fail at
run time for data-dependent reasons.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .bytecode import Function, Instruction, Program
from .errors import AssembleError

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_LABEL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*):\Z")
_INTEGER = re.compile(r"[+-]?\d+\Z")

_ZERO_OPERAND = frozenset(
    {
        "POP",
        "DUP",
        "ADD",
        "SUB",
        "MUL",
        "NEG",
        "LT",
        "LE",
        "EQ",
        "NOT",
        "LEN",
        "GET",
        "SET",
        "APPEND",
        "RETURN",
        "THROW",
        "RERAISE",
        "END_TRY",
        "YIELD",
        "YIELD_FROM",
    }
)
_SLOT_OPERAND = frozenset({"LOAD_LOCAL", "STORE_LOCAL"})
_JUMP_OPERAND = frozenset({"JMP", "JZ", "JNZ", "TRY"})
_STRING_ESCAPES = (
    ("\\", "\\"),
    ("'", "'"),
    ('"', '"'),
    ("n", "\n"),
    ("t", "\t"),
    ("r", "\r"),
    ("0", "\0"),
)


@dataclass
class _Draft:
    """Mutable per-function accumulator used during assembly."""

    name: str
    arity: int
    nlocals: int
    line: int
    items: list[tuple[int, str, list[str]]] = field(default_factory=list)
    labels: dict[str, tuple[int, int]] = field(default_factory=dict)


def _strip_comment(line: str) -> str:
    """Remove a trailing ``#`` or ``;`` comment that is outside a string."""
    quote: str | None = None
    escaped = False
    for index, char in enumerate(line):
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in ("'", '"'):
            quote = char
        elif char in ("#", ";"):
            return line[:index]
    return line


def _tokenize(line: str) -> list[str]:
    """Split a comment-free line into whitespace-separated tokens."""
    tokens: list[str] = []
    index = 0
    length = len(line)
    while index < length:
        char = line[index]
        if char.isspace():
            index += 1
            continue
        if char in ("'", '"'):
            start = index
            quote = char
            index += 1
            while index < length:
                current = line[index]
                if current == "\\":
                    index += 2
                    continue
                index += 1
                if current == quote:
                    break
            tokens.append(line[start:index])
            continue
        start = index
        while index < length and not line[index].isspace():
            index += 1
        tokens.append(line[start:index])
    return tokens


def _escape_text(escape: str) -> str | None:
    """Return the replacement text for a string escape, or ``None`` if unsupported."""
    for char, text in _STRING_ESCAPES:
        if char == escape:
            return text
    return None


def _parse_string(token: str, line: int) -> str:
    """Decode a single- or double-quoted string literal token."""
    quote = token[0]
    if len(token) < 2 or token[-1] != quote:
        raise AssembleError(f"line {line}: unterminated string literal")
    body = token[1:-1]
    out: list[str] = []
    index = 0
    while index < len(body):
        char = body[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        index += 1
        if index >= len(body):
            raise AssembleError(f"line {line}: dangling escape in string literal")
        escape = body[index]
        index += 1
        replacement = _escape_text(escape)
        if replacement is None:
            raise AssembleError(f"line {line}: unsupported escape sequence \\{escape}")
        out.append(replacement)
    return "".join(out)


def _parse_constant(token: str, line: int) -> object:
    """Decode a ``CONST`` operand into ``None``, ``bool``, ``int`` or ``str``."""
    if token == "true":
        return True
    if token == "false":
        return False
    if token == "none":
        return None
    if token[0] in ("'", '"'):
        return _parse_string(token, line)
    if _INTEGER.match(token):
        return int(token)
    raise AssembleError(f"line {line}: invalid constant {token!r}")


def _integer_operand(token: str, line: int, mnemonic: str, minimum: int) -> int:
    """Parse an integer operand and enforce its lower bound."""
    if not _INTEGER.match(token):
        raise AssembleError(f"line {line}: {mnemonic} expects an integer, got {token!r}")
    value = int(token)
    if value < minimum:
        raise AssembleError(f"line {line}: {mnemonic} operand must be >= {minimum}, got {value}")
    return value


def _start_function(tokens: list[str], line: int) -> _Draft:
    """Parse a ``.func <name> <arity> <locals>`` header."""
    if len(tokens) != 4:
        raise AssembleError(f"line {line}: expected '.func <name> <arity> <locals>'")
    name = tokens[1]
    if not _IDENTIFIER.match(name):
        raise AssembleError(f"line {line}: invalid function name {name!r}")
    arity = _integer_operand(tokens[2], line, ".func arity", 0)
    nlocals = _integer_operand(tokens[3], line, ".func locals", 0)
    if nlocals < arity:
        raise AssembleError(
            f"line {line}: function {name!r} declares {nlocals} local slot(s) "
            f"but takes {arity} argument(s)"
        )
    return _Draft(name=name, arity=arity, nlocals=nlocals, line=line)


def _build_instruction(draft: _Draft, line: int, op: str, operands: list[str]) -> Instruction:
    """Turn one parsed instruction line into a validated ``Instruction``."""
    if op in _ZERO_OPERAND:
        if operands:
            raise AssembleError(f"line {line}: {op} takes no operands")
        return Instruction(op)
    if op in _SLOT_OPERAND:
        if len(operands) != 1:
            raise AssembleError(f"line {line}: {op} expects exactly one local slot")
        slot = _integer_operand(operands[0], line, op, 0)
        if slot >= draft.nlocals:
            raise AssembleError(
                f"line {line}: {op} slot {slot} is out of range for "
                f"function {draft.name!r} with {draft.nlocals} local slot(s)"
            )
        return Instruction(op, slot)
    if op in _JUMP_OPERAND:
        if len(operands) != 1:
            raise AssembleError(f"line {line}: {op} expects exactly one label")
        label = operands[0]
        if label not in draft.labels:
            raise AssembleError(f"line {line}: {op} references unknown label {label!r}")
        return Instruction(op, draft.labels[label][1])
    if op == "CONST":
        if len(operands) != 1:
            raise AssembleError(f"line {line}: CONST expects exactly one literal")
        return Instruction(op, _parse_constant(operands[0], line))
    if op == "CALL":
        if len(operands) != 2:
            raise AssembleError(f"line {line}: expected 'CALL <function> <argc>'")
        name = operands[0]
        if not _IDENTIFIER.match(name):
            raise AssembleError(f"line {line}: invalid callee name {name!r}")
        argc = _integer_operand(operands[1], line, "CALL argc", 0)
        return Instruction(op, name, argc)
    if op == "LIST":
        if len(operands) != 1:
            raise AssembleError(f"line {line}: LIST expects exactly one element count")
        count = _integer_operand(operands[0], line, "LIST", 0)
        return Instruction(op, count)
    raise AssembleError(f"line {line}: unknown opcode {op!r}")


def _finish_function(draft: _Draft) -> Function:
    """Build the immutable ``Function`` for a completed draft."""
    if not draft.items:
        raise AssembleError(f"line {draft.line}: function {draft.name!r} has no instructions")
    for label, (label_line, target) in draft.labels.items():
        if target >= len(draft.items):
            raise AssembleError(
                f"line {label_line}: label {label!r} does not precede an instruction"
            )
    code = tuple(
        _build_instruction(draft, line, op, operands) for line, op, operands in draft.items
    )
    is_generator = any(instruction.op in ("YIELD", "YIELD_FROM") for instruction in code)
    return Function(
        name=draft.name,
        arity=draft.arity,
        nlocals=draft.nlocals,
        code=code,
        is_generator=is_generator,
    )


def _validate_calls(functions: dict[str, Function]) -> None:
    """Check that every ``CALL`` names a known function with a matching arity."""
    for function in functions.values():
        for instruction in function.code:
            if instruction.op != "CALL":
                continue
            target = functions.get(str(instruction.arg))
            if target is None:
                raise AssembleError(
                    f"function {function.name!r} calls unknown function {instruction.arg!r}"
                )
            if target.arity != instruction.arg2:
                raise AssembleError(
                    f"function {function.name!r} calls {target.name!r} with "
                    f"{instruction.arg2} argument(s) but it takes {target.arity}"
                )


def assemble(source: str) -> Program:
    """Assemble Kestrel source text into an immutable ``Program``.

    Raises:
        TypeError: if ``source`` is not a string.
        AssembleError: if the source is malformed; the message includes the
            offending line number whenever the problem is line-local.
    """
    if not isinstance(source, str):
        raise TypeError("assemble() expects a source string")
    drafts: list[_Draft] = []
    current: _Draft | None = None
    for line_number, raw_line in enumerate(source.splitlines(), start=1):
        line = _strip_comment(raw_line).strip()
        if not line:
            continue
        tokens = _tokenize(line)
        if not tokens:
            continue
        head = tokens[0]
        if head == ".func":
            current = _start_function(tokens, line_number)
            if any(draft.name == current.name for draft in drafts):
                raise AssembleError(
                    f"line {line_number}: duplicate function name {current.name!r}"
                )
            drafts.append(current)
            continue
        if current is None:
            raise AssembleError(
                f"line {line_number}: instruction or label outside of a .func block"
            )
        label_match = _LABEL.match(head)
        if label_match:
            if len(tokens) != 1:
                raise AssembleError(f"line {line_number}: unexpected tokens after a label")
            label = label_match.group(1)
            if label in current.labels:
                raise AssembleError(f"line {line_number}: duplicate label {label!r}")
            current.labels[label] = (line_number, len(current.items))
            continue
        current.items.append((line_number, head, tokens[1:]))
    if not drafts:
        raise AssembleError("source defines no functions")
    functions = {draft.name: _finish_function(draft) for draft in drafts}
    _validate_calls(functions)
    return Program(functions=functions)


__all__ = ("assemble",)
