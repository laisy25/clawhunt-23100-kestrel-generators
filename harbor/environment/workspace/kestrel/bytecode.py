"""Immutable value types describing assembled Kestrel bytecode."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Instruction:
    """One bytecode instruction.

    ``op`` is the mnemonic, ``arg`` the primary operand and ``arg2`` the
    optional secondary operand (used only by ``CALL``).  Jump targets are
    stored as absolute instruction indices inside the owning function.
    """

    op: str
    arg: object = None
    arg2: object = None


@dataclass(frozen=True)
class Function:
    """A compiled Kestrel function: entry metadata plus its instruction tuple."""

    name: str
    arity: int
    nlocals: int
    code: tuple[Instruction, ...]
    is_generator: bool = False


@dataclass(frozen=True)
class Program:
    """A complete Kestrel program: a mapping from function name to function."""

    functions: dict[str, Function] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.functions, dict):
            raise TypeError("Program.functions must be a dict")


__all__ = ["Function", "Instruction", "Program"]
