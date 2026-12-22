"""Shared execution state for Kestrel frames and non-local control flow.

Ordinary function calls and suspended generator activations are both described
by a mutable ``_Frame``.  Function returns and generator suspensions travel as
private ``BaseException`` subclasses that the VM unwinds itself; Kestrel
``TRY`` handlers only ever see ``VelaException`` subclasses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .bytecode import Function


class _Return(BaseException):
    """Internal control-flow signal used to unwind one function call."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        super().__init__()
        self.value = value


class _Yield(BaseException):
    """Internal control-flow signal used to suspend a generator frame."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        super().__init__()
        self.value = value


class _ResumeAction(Protocol):
    """A pending resume operation (``send``/``throw``/``close``) for a frame."""

    def apply(self, frame: _Frame) -> None:
        """Deliver this operation at the frame's current suspension point."""
        ...


@dataclass
class _Frame:
    """Mutable execution state of one function or generator activation."""

    function: Function
    locals: list[object]
    stack: list[object] = field(default_factory=list)
    pc: int = 0
    handlers: list[tuple[int, int]] = field(default_factory=list)
    active_exc: BaseException | None = None
    suspension: str | None = None
    delegate: object | None = None
    delegate_index: int = 0
