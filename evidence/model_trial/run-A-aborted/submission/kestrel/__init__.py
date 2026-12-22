"""Kestrel: a small stack-based bytecode virtual machine.

Public API::

    from kestrel import assemble, VM, VelaException

    program = assemble(source_text)
    vm = VM(program)
    result = vm.call("main", [])

The normative language and runtime specification is ``docs/SPEC.md``.
"""

from .assembler import assemble
from .bytecode import Function, Instruction, Program
from .errors import (
    AssembleError,
    GeneratorExit,
    GeneratorProtocolError,
    KestrelError,
    VelaException,
    VMError,
)
from .generator import Generator
from .vm import VM

__all__ = (
    "VM",
    "AssembleError",
    "Function",
    "Generator",
    "GeneratorExit",
    "GeneratorProtocolError",
    "Instruction",
    "KestrelError",
    "Program",
    "VMError",
    "VelaException",
    "assemble",
)
