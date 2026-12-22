"""Generator objects and the resumable execution machinery for Kestrel.

A generator object owns a suspended :class:`~kestrel.vm._Frame` and implements
the Python-facing ``send`` / ``throw`` / ``close`` protocol from
``docs/SPEC.md`` section 5.  ``YIELD_FROM`` delegation (section 6) is managed
here as well: while a generator is suspended inside a delegation, resume
operations are forwarded to the active delegate and its outcomes are mapped
back to the outer generator's suspension point.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from .errors import GeneratorExit, GeneratorProtocolError, VelaException, VMError

if TYPE_CHECKING:
    from .vm import VM, _Frame

_CREATED = "created"
_RUNNING = "running"
_SUSPENDED = "suspended"
_CLOSED = "closed"

_NO_YIELD = object()


class _Yield(BaseException):
    """Internal signal raised when a frame suspends at ``YIELD``."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        super().__init__()
        self.value = value


class _Delegate(BaseException):
    """Internal signal raised when a frame enters ``YIELD_FROM``."""

    __slots__ = ("target",)

    def __init__(self, target: object) -> None:
        super().__init__()
        self.target = target


class Generator:
    """A suspended activation of a Kestrel generator function.

    Instances are produced by ``VM.call`` and by a ``CALL`` instruction naming
    a generator function.  They start in the ``created`` state and expose the
    ``send`` / ``throw`` / ``close`` protocol documented in ``docs/SPEC.md``.
    """

    __slots__ = ("_delegate", "_frame", "_list_index", "_list_items", "_state", "_vm")

    def __init__(self, vm: VM, frame: _Frame) -> None:
        """Bind ``frame`` to the VM that will execute it."""
        self._vm = vm
        self._frame = frame
        self._state = _CREATED
        self._delegate: Generator | None = None
        self._list_items: list[object] | None = None
        self._list_index = 0

    def __iter__(self) -> Generator:
        """Return this generator, which is its own iterator."""
        return self

    def __next__(self) -> object:
        """Resume with ``None`` and return the next yielded value."""
        return self.send(None)

    def send(self, value: object = None) -> object:
        """Resume the generator so that ``value`` becomes the current result."""
        if self._state == _RUNNING:
            raise GeneratorProtocolError("cannot send to a running generator")
        if self._state == _CLOSED:
            raise StopIteration(None)
        if self._state == _CREATED:
            if value is not None:
                raise TypeError("cannot send a non-None value into a just-started generator")
            return self._resume("start", None, closing=False)
        return self._resume("send", value, closing=False)

    def throw(self, exc: VelaException) -> object:
        """Deliver ``exc`` at the suspension point and resume the generator."""
        if not isinstance(exc, VelaException):
            raise TypeError("throw() expects a VelaException instance")
        if self._state == _RUNNING:
            raise GeneratorProtocolError("cannot throw into a running generator")
        if self._state == _CLOSED:
            raise exc
        if self._state == _CREATED:
            self._state = _CLOSED
            raise exc
        return self._resume("throw", exc, closing=False)

    def close(self) -> None:
        """Shut the generator down, injecting ``GeneratorExit`` if suspended."""
        if self._state == _RUNNING:
            raise GeneratorProtocolError("cannot close a running generator")
        if self._state == _CLOSED:
            return None
        if self._state == _CREATED:
            self._state = _CLOSED
            return None
        self._resume("close", None, closing=True)
        return None

    def _resume(self, action: str, payload: object, closing: bool = False) -> object:
        """Run one resume operation and update the generator state."""
        self._state = _RUNNING
        try:
            yielded = self._advance(action, payload)
        except (StopIteration, GeneratorExit):
            self._state = _CLOSED
            if closing:
                return None
            raise
        except BaseException:
            self._state = _CLOSED
            raise
        if closing:
            self._state = _CLOSED
            self._clear_delegation()
            raise GeneratorProtocolError("generator ignored GeneratorExit")
        self._state = _SUSPENDED
        return yielded

    def _advance(self, action: str, payload: object) -> object:
        """Apply a resume action at the suspension point and run the body."""
        yielded = _NO_YIELD
        delegate = self._delegate
        if delegate is not None:
            if action == "close":
                try:
                    delegate.close()
                except VelaException as exc:
                    self._delegate = None
                    yielded = self._deliver_at_yield_from(exc)
                except (VMError, GeneratorProtocolError):
                    self._delegate = None
                    raise
                else:
                    self._delegate = None
                    yielded = self._deliver_at_yield_from(GeneratorExit())
            else:
                try:
                    if action == "send":
                        yielded = delegate.send(payload)
                    else:
                        yielded = delegate.throw(cast(VelaException, payload))
                except StopIteration as stop:
                    self._delegate = None
                    self._frame.stack.append(stop.value)
                except VelaException as exc:
                    self._delegate = None
                    yielded = self._deliver_at_yield_from(exc)
                except (VMError, GeneratorProtocolError):
                    self._delegate = None
                    raise
        elif self._list_items is not None:
            yielded = self._step_list_delegate(self._list_items, action, payload)
        elif action == "start":
            yielded = _NO_YIELD
        elif action == "send":
            self._frame.stack.append(payload)
        elif action == "throw":
            exc = cast(BaseException, payload)
            if self._vm._deliver_exception(self._frame, exc):
                yielded = _NO_YIELD
            else:
                raise exc
        elif self._vm._deliver_exception(self._frame, GeneratorExit()):
            yielded = _NO_YIELD
        else:
            raise GeneratorExit()
        while yielded is _NO_YIELD:
            try:
                result = self._vm._execute(self._frame)
            except _Yield as signal:
                return signal.value
            except _Delegate as signal:
                target = signal.target
                if isinstance(target, list):
                    if target:
                        self._list_items = target
                        self._list_index = 1
                        return target[0]
                    self._frame.stack.append(None)
                    continue
                delegate = cast("Generator", target)
                try:
                    yielded = delegate.send(None)
                except StopIteration as stop:
                    self._frame.stack.append(stop.value)
                    continue
                except VelaException as exc:
                    if self._vm._deliver_exception(self._frame, exc):
                        continue
                    raise
                self._delegate = delegate
                return yielded
            raise StopIteration(result)
        return yielded

    def _step_list_delegate(self, items: list[object], action: str, payload: object) -> object:
        """Advance an active list delegation for one resume operation."""
        if action == "send":
            if payload is not None:
                self._clear_delegation()
                raise GeneratorProtocolError(
                    "cannot send a non-None value into a list delegation"
                )
            if self._list_index < len(items):
                item = items[self._list_index]
                self._list_index += 1
                return item
            self._clear_delegation()
            self._frame.stack.append(None)
            return _NO_YIELD
        self._clear_delegation()
        if action == "throw":
            return self._deliver_at_yield_from(cast(BaseException, payload))
        return self._deliver_at_yield_from(GeneratorExit())

    def _deliver_at_yield_from(self, exc: BaseException) -> object:
        """Deliver ``exc`` to the frame's handler at its ``YIELD_FROM`` instruction."""
        if self._vm._deliver_exception(self._frame, exc):
            return _NO_YIELD
        raise exc

    def _clear_delegation(self) -> None:
        """Forget any active delegation state."""
        self._delegate = None
        self._list_items = None
        self._list_index = 0


__all__ = ["Generator"]
