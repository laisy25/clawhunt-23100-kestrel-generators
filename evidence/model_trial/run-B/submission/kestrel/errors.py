"""Exception hierarchy used across the Kestrel virtual machine."""

from __future__ import annotations


class KestrelError(Exception):
    """Base class for every error raised by Kestrel."""


class AssembleError(KestrelError):
    """Raised when assembly source text is malformed."""


class VMError(KestrelError):
    """Raised for an invalid program or a runtime type/stack error.

    ``VMError`` describes a broken program or a bad operand, so it is *not*
    catchable by the bytecode ``TRY`` instruction.
    """


class VelaException(KestrelError):
    """A user-level exception raised by ``THROW`` or injected by the protocol.

    ``value`` is the arbitrary VM value carried by the exception.  Unlike
    ``VMError``, a ``VelaException`` may be caught by ``TRY``.
    """

    def __init__(self, value: object) -> None:
        super().__init__(value)
        self.value = value


class GeneratorExit(VelaException):
    """The exception delivered into a suspended generator by ``close()``."""

    def __init__(self) -> None:
        super().__init__(None)


class GeneratorProtocolError(KestrelError):
    """Raised when the generator protocol itself is misused.

    Examples: sending a non-``None`` value into a just-started generator,
    resuming a generator that is already running, or ignoring a
    ``GeneratorExit`` by yielding.  This is a runtime error, not a user-level
    exception, so ``TRY`` cannot catch it.
    """
