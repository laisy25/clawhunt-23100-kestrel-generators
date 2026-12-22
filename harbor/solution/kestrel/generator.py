"""Generator objects: suspension, resumption and ``yield from`` delegation.

A ``Generator`` owns the frame of one generator-function activation.  Resuming
it runs that frame until the next ``YIELD`` (a ``_Suspend`` signal), normal
completion (``RETURN``), or an exception.  While a ``YIELD_FROM`` delegation is
active, the generator forwards every resume operation to its delegate and only
continues its own frame when the delegation finishes; see ``docs/SPEC.md``
sections 5 and 6 for the authoritative semantics.
"""

from __future__ import annotations

from .bytecode import Function
from .errors import (
    GeneratorExit,
    GeneratorProtocolError,
    KestrelError,
    VelaException,
    VMError,
)
from .vm import VM, _deliver, _Frame, _Suspend

_EXHAUSTED = object()


class _ListDelegate:
    """Snapshot iterator used when ``YIELD_FROM`` delegates to a list."""

    __slots__ = ("_index", "_items")

    def __init__(self, items: list[object]) -> None:
        self._items = list(items)
        self._index = 0

    def take(self) -> object:
        """Return the next snapshot element, or the exhausted sentinel."""
        if self._index >= len(self._items):
            return _EXHAUSTED
        value = self._items[self._index]
        self._index += 1
        return value


class Generator:
    """A lazy, resumable Kestrel generator.

    Instances are created by calling a generator function through ``VM.call``
    or the bytecode ``CALL`` instruction.  Python code drives them with the
    standard protocol: ``iter``, ``next``, ``send``, ``throw`` and ``close``.
    """

    def __init__(self, vm: VM, function: Function, args: list[object]) -> None:
        """Create a generator in the ``created`` state without running it."""
        self._vm = vm
        self._frame = _Frame(
            function=function,
            locals=list(args) + [None] * (function.nlocals - len(args)),
        )
        self._frame.owner = self
        self._state = "created"
        self._started = False
        self._delegate: Generator | _ListDelegate | None = None

    def __iter__(self) -> Generator:
        """Return the generator itself."""
        return self

    def __next__(self) -> object:
        """Resume the generator with ``None`` (``next(g)``)."""
        return self.send(None)

    def send(self, value: object) -> object:
        """Resume the generator; ``value`` becomes the pending ``YIELD`` result."""
        if self._state == "running":
            raise GeneratorProtocolError("generator already running")
        if self._state == "closed":
            raise StopIteration(None)
        if self._state == "created" and value is not None:
            raise TypeError("can't send non-None value to a just-started generator")
        return self._resume("send", value)

    def throw(self, exc: VelaException) -> object:
        """Deliver ``exc`` at the current suspension point and resume."""
        if not isinstance(exc, VelaException):
            raise TypeError("throw() expects a VelaException instance")
        if self._state == "running":
            raise GeneratorProtocolError("generator already running")
        if self._state == "closed":
            raise exc
        if self._state == "created":
            self._state = "closed"
            raise exc
        return self._resume("throw", exc)

    def close(self) -> None:
        """Shut the generator down, running its cleanup via ``GeneratorExit``."""
        if self._state == "closed":
            return None
        if self._state == "running":
            raise GeneratorProtocolError("generator already running")
        if self._state == "created":
            self._state = "closed"
            return None
        try:
            self._resume("close", GeneratorExit())
        except GeneratorExit:
            return None
        except StopIteration:
            return None
        self._state = "closed"
        raise GeneratorProtocolError("generator ignored GeneratorExit")

    # ------------------------------------------------------------------
    # delegation
    # ------------------------------------------------------------------

    def _begin_delegation(self, frame: _Frame, target: object) -> None:
        """Start a ``YIELD_FROM`` on ``target`` inside ``frame``.

        Starts the delegate, then either yields its first value (``_Suspend``),
        pushes its immediate return value and lets the frame continue, or
        delivers its exception at the ``YIELD_FROM`` instruction.
        """
        if isinstance(target, Generator):
            if target._state == "running":
                raise GeneratorProtocolError("cannot delegate to a running generator")
            try:
                yielded = target.send(None)
            except StopIteration as stop:
                frame.stack.append(stop.value)
                return
            except VelaException as exc:
                if _deliver(frame, exc):
                    return
                raise
            self._delegate = target
            raise _Suspend(yielded)
        if isinstance(target, list):
            delegate = _ListDelegate(target)
            first = delegate.take()
            if first is _EXHAUSTED:
                frame.stack.append(None)
                return
            self._delegate = delegate
            raise _Suspend(first)
        raise VMError("YIELD_FROM expects a generator or a list")

    def _forward(self, mode: str, value: object) -> tuple[str, object]:
        """Forward one resume operation to the active delegate.

        Returns ``("yield", value)``, ``("done", return_value)`` or
        ``("raise", exception)``; runtime errors such as
        ``GeneratorProtocolError`` propagate directly.
        """
        delegate = self._delegate
        if isinstance(delegate, _ListDelegate):
            return self._forward_list(delegate, mode, value)
        if mode == "close":
            try:
                delegate.close()
            except VelaException as exc:
                return ("raise", exc)
            return ("raise", GeneratorExit())
        try:
            if mode == "send":
                yielded = delegate.send(value)
            else:
                yielded = delegate.throw(value)
        except StopIteration as stop:
            return ("done", stop.value)
        except VelaException as exc:
            return ("raise", exc)
        return ("yield", yielded)

    def _forward_list(
        self, delegate: _ListDelegate, mode: str, value: object
    ) -> tuple[str, object]:
        """Forward one resume operation to a list delegate."""
        if mode == "send":
            if value is not None:
                raise GeneratorProtocolError(
                    "cannot send a non-None value to a list delegate"
                )
            item = delegate.take()
            if item is _EXHAUSTED:
                return ("done", None)
            return ("yield", item)
        if mode == "throw":
            return ("raise", value)
        if mode == "close":
            return ("raise", GeneratorExit())
        raise GeneratorProtocolError(f"unsupported resume mode {mode!r}")

    # ------------------------------------------------------------------
    # execution
    # ------------------------------------------------------------------

    def _resume(self, mode: str, value: object) -> object:
        """Drive the generator frame (or its delegate) to the next boundary.

        Returns the yielded value for a suspension, or raises ``StopIteration``
        on completion, ``VelaException`` for user exceptions and the relevant
        runtime error otherwise.
        """
        if not self._started:
            self._started = True
            mode = "start"
            value = None
        self._state = "running"
        frame = self._frame
        try:
            while True:
                if self._delegate is not None:
                    kind, payload = self._forward(mode, value)
                    if kind == "yield":
                        self._state = "suspended"
                        return payload
                    if kind == "done":
                        self._delegate = None
                        frame.stack.append(payload)
                        mode = "continue"
                    else:
                        self._delegate = None
                        mode = "throw"
                        value = payload
                if mode == "send":
                    frame.stack.append(value)
                elif mode in ("throw", "close"):
                    if not _deliver(frame, value):
                        self._state = "closed"
                        raise value
                try:
                    result = self._vm._execute(frame)
                except _Suspend as pause:
                    self._state = "suspended"
                    return pause.value
                except VelaException as exc:
                    self._state = "closed"
                    raise exc
                except KestrelError:
                    self._state = "closed"
                    raise
                self._state = "closed"
                raise StopIteration(result)
        finally:
            if self._state == "running":
                self._state = "closed"


__all__ = ["Generator"]
