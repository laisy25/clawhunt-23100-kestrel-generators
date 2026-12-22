"""Generator objects, the resume protocol and ``YIELD_FROM`` delegation.

A generator object wraps one suspended Kestrel activation (a ``_Frame``) and
implements the Python generator protocol.  ``YIELD`` suspends the frame by
raising ``_Yield``; resume operations are delivered back into the frame by
``_Resume`` objects, which also forward through ``YIELD_FROM`` delegates.
"""

from __future__ import annotations

from collections.abc import Callable

from .bytecode import Function
from .errors import GeneratorExit, GeneratorProtocolError, VelaException, VMError
from .runtime import _Frame, _ResumeAction, _Yield

__all__ = ("Generator", "begin_yield_from")

_FrameRunner = Callable[[_Frame, _ResumeAction | None], object]


class Generator:
    """A lazy Kestrel generator object.

    Generators are created by calling a generator function (from bytecode
    ``CALL`` or ``VM.call``) and follow the Python generator protocol:
    ``iter``/``next``/``send``/``throw``/``close``.  The body starts on the
    first resume and every suspension preserves the frame's locals, operand
    stack, handler stack and instruction pointer.
    """

    def __init__(self, runner: _FrameRunner, function: Function, args: list[object]) -> None:
        """Create a generator in the ``created`` state without running its body."""
        self._runner = runner
        self._frame = _Frame(
            function=function,
            locals=list(args) + [None] * (function.nlocals - len(args)),
        )
        self._state = "created"

    def __iter__(self) -> Generator:
        """Return this generator object; generators are their own iterators."""
        return self

    def __next__(self) -> object:
        """Resume with ``None`` and return the next yielded value."""
        return self.send(None)

    def send(self, value: object = None) -> object:
        """Resume the generator, making ``value`` the result of its suspension.

        Returns the next yielded value.  Raises ``StopIteration`` when the body
        completes: the completing call carries the ``RETURN`` value, while any
        later resume on the closed generator raises ``StopIteration(None)``.
        Sending a non-``None`` value into a just-started generator raises
        ``TypeError``; resuming a running generator raises
        ``GeneratorProtocolError``.
        """
        if self._state == "running":
            raise GeneratorProtocolError("cannot send into a running generator")
        if self._state == "closed":
            raise StopIteration(None)
        if self._state == "created":
            if value is not None:
                raise TypeError("can't send non-None value to a just-started generator")
            return self._drive(None, closing=False)
        return self._drive(_Resume("send", value), closing=False)

    def throw(self, exc: object) -> object:
        """Deliver ``exc`` at the suspension point and return the next yielded value.

        ``exc`` must be a ``VelaException`` instance (``GeneratorExit``
        included); any other value raises ``TypeError`` without changing the
        state.  Throwing into a closed generator re-raises ``exc`` unchanged,
        while throwing into a created generator closes it without running the
        body.
        """
        if not isinstance(exc, VelaException):
            raise TypeError("throw() expects a VelaException instance")
        if self._state == "running":
            raise GeneratorProtocolError("cannot throw into a running generator")
        if self._state == "closed":
            raise exc
        if self._state == "created":
            self._state = "closed"
            raise exc
        return self._drive(_Resume("throw", exc), closing=False)

    def close(self) -> None:
        """Shut the generator down by raising ``GeneratorExit`` at its suspension.

        A created or already closed generator is closed without running any
        body code.  For a suspended generator its ``TRY`` handlers run; a
        handler that yields instead of finishing is rejected with
        ``GeneratorProtocolError``.
        """
        if self._state == "running":
            raise GeneratorProtocolError("cannot close a running generator")
        if self._state == "closed":
            return None
        if self._state == "created":
            self._state = "closed"
            return None
        self._drive(_Resume("close", None), closing=True)
        return None

    def _is_running(self) -> bool:
        """Return whether the generator is currently executing."""
        return self._state == "running"

    def _drive(self, resume: _ResumeAction | None, closing: bool) -> object:
        """Run the body from its current suspension until it yields or ends."""
        self._state = "running"
        try:
            result = self._runner(self._frame, resume)
        except _Yield as suspension:
            return self._handle_yield(suspension.value, closing)
        except VelaException as exc:
            self._state = "closed"
            if closing and isinstance(exc, GeneratorExit):
                return None
            raise
        except BaseException:
            self._state = "closed"
            raise
        self._state = "closed"
        if closing:
            return None
        raise StopIteration(result)

    def _handle_yield(self, value: object, closing: bool) -> object:
        """Record a suspension, or reject a yield that happened during ``close``."""
        if closing:
            self._state = "closed"
            raise GeneratorProtocolError("generator ignored GeneratorExit")
        self._state = "suspended"
        return value


class _Resume:
    """One pending ``send``/``throw``/``close`` operation for a suspended frame."""

    __slots__ = ("kind", "value")

    def __init__(self, kind: str, value: object) -> None:
        """Store the operation ``kind`` and its ``value``."""
        self.kind = kind
        self.value = value

    def apply(self, frame: _Frame) -> None:
        """Deliver this operation at ``frame``'s current suspension point."""
        suspension = frame.suspension
        if suspension == "yield":
            self._apply_to_yield(frame)
        elif suspension == "generator":
            self._apply_to_generator(frame)
        elif suspension == "list":
            self._apply_to_list(frame)
        else:
            raise VMError("generator is not suspended at a resumable point")

    def _pending_exception(self) -> BaseException:
        """Return the exception carried by a ``throw`` operation."""
        exc = self.value
        if isinstance(exc, BaseException):
            return exc
        raise VMError("pending throw operation does not carry an exception")

    def _apply_to_yield(self, frame: _Frame) -> None:
        """Resume a frame suspended at ``YIELD``."""
        frame.suspension = None
        if self.kind == "send":
            frame.stack.append(self.value)
        elif self.kind == "throw":
            raise self._pending_exception()
        else:
            raise GeneratorExit()

    def _apply_to_generator(self, frame: _Frame) -> None:
        """Forward the operation to the generator named by ``YIELD_FROM``."""
        delegate = frame.delegate
        if not isinstance(delegate, Generator):
            raise VMError("corrupt generator delegation state")
        if self.kind == "close":
            self._forward_close(frame, delegate)
        else:
            self._forward_resume(frame, delegate)

    def _forward_resume(self, frame: _Frame, delegate: Generator) -> None:
        """Forward ``send`` or ``throw`` to ``delegate`` and mirror its outcome."""
        try:
            if self.kind == "send":
                yielded = delegate.send(self.value)
            else:
                yielded = delegate.throw(self.value)
        except StopIteration as stop:
            _end_delegation(frame)
            frame.stack.append(stop.value)
            return
        except BaseException:
            _end_delegation(frame)
            raise
        raise _Yield(yielded)

    def _forward_close(self, frame: _Frame, delegate: Generator) -> None:
        """Close ``delegate`` and then deliver ``GeneratorExit`` to the outer frame."""
        try:
            delegate.close()
        except BaseException:
            _end_delegation(frame)
            raise
        _end_delegation(frame)
        raise GeneratorExit()

    def _apply_to_list(self, frame: _Frame) -> None:
        """Handle ``send``/``throw``/``close`` while delegating to a list snapshot."""
        if self.kind == "send":
            self._advance_list(frame)
            return
        _end_delegation(frame)
        if self.kind == "throw":
            raise self._pending_exception()
        raise GeneratorExit()

    def _advance_list(self, frame: _Frame) -> None:
        """Take one step through a list snapshot delegated by ``YIELD_FROM``."""
        if self.value is not None:
            _end_delegation(frame)
            raise GeneratorProtocolError(
                "YIELD_FROM: cannot send a non-None value while delegating to a list"
            )
        snapshot = frame.delegate
        if not isinstance(snapshot, list):
            raise VMError("corrupt list delegation state")
        index = frame.delegate_index
        if index < len(snapshot):
            frame.delegate_index = index + 1
            raise _Yield(snapshot[index])
        _end_delegation(frame)
        frame.stack.append(None)


def _end_delegation(frame: _Frame) -> None:
    """Clear the frame's active ``YIELD_FROM`` delegation state."""
    frame.suspension = None
    frame.delegate = None
    frame.delegate_index = 0


def begin_yield_from(frame: _Frame, target: object) -> None:
    """Execute a ``YIELD_FROM`` instruction against ``target``.

    ``target`` must be a generator object or a list; any other value raises
    ``VMError``.  The function returns immediately with the delegation result
    pushed onto ``frame`` when the target completes at once, or raises
    ``_Yield`` to suspend the frame while delegating.
    """
    if isinstance(target, Generator):
        _begin_generator_delegation(frame, target)
    elif isinstance(target, list):
        _begin_list_delegation(frame, target)
    else:
        raise VMError("YIELD_FROM expects a generator or a list")


def _begin_generator_delegation(frame: _Frame, delegate: Generator) -> None:
    """Start delegating to ``delegate``, suspending the frame if it yields."""
    if delegate._is_running():
        raise GeneratorProtocolError("YIELD_FROM: cannot delegate to a running generator")
    frame.suspension = "generator"
    frame.delegate = delegate
    frame.delegate_index = 0
    try:
        yielded = delegate.send(None)
    except StopIteration as stop:
        _end_delegation(frame)
        frame.stack.append(stop.value)
        return
    except BaseException:
        _end_delegation(frame)
        raise
    raise _Yield(yielded)


def _begin_list_delegation(frame: _Frame, target: list[object]) -> None:
    """Yield a snapshot of ``target``'s elements, starting with the first one."""
    snapshot = list(target)
    if not snapshot:
        frame.stack.append(None)
        return
    frame.suspension = "list"
    frame.delegate = snapshot
    frame.delegate_index = 1
    raise _Yield(snapshot[0])
