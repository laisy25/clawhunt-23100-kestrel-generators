# Kestrel VM

A small, deterministic, pure-Python stack virtual machine.  Programs are
written in a compact assembly language and executed by `kestrel.VM`.

```
kestrel/
  errors.py      exception hierarchy (KestrelError, VMError, VelaException, GeneratorExit, ...)
  bytecode.py    Instruction / Function / Program value types
  assembler.py   textual assembly -> validated Program
  vm.py          frames, operand stack, base instructions, TRY/THROW unwinding
tests/test_public.py   38 protected acceptance tests for the base runtime
docs/SPEC.md           authoritative language & runtime specification
```

## Status

The base runtime is complete and tested: values, locals, arithmetic, lists,
branches, function calls (including recursion), and the `TRY` / `END_TRY` /
`THROW` / `RERAISE` exception system.  `tests/test_public.py` passes.

The assembler already recognises `YIELD` and `YIELD_FROM` and marks any
function that contains them as a generator, but **generator support is not
implemented yet**: calling a generator function raises `VMError`, and the
`YIELD` / `YIELD_FROM` instructions are rejected.  The Python-facing generator
protocol (`send` / `throw` / `close`), `yield from` delegation and the
interaction with exceptions and cleanup are the feature you need to build.

## Run

```bash
python -m pytest -q                  # 38 public tests
python -m ruff check kestrel tests   # optional style check
```

Python >= 3.10; pytest 9.2.0; no third-party runtime dependencies; no network.

## Example

```python
from kestrel import assemble, VM

program = assemble("""
.func add 2 2
    LOAD_LOCAL 0
    LOAD_LOCAL 1
    ADD
    RETURN
""")
print(VM(program).call("add", [2, 40]))     # 42
```

## Task summary

Implement **generators** in the runtime so that the semantics in
`docs/SPEC.md` sections 5 and 6 hold exactly:

* generator functions return a lazy generator object; bodies start on the
  first resume and suspend at `YIELD`, preserving locals, operand stack,
  handler stack and instruction pointer;
* the `send` / `throw` / `close` protocol, including `StopIteration` return
  values, `GeneratorExit` injection, `GeneratorProtocolError` on misuse, and
  reentrancy protection;
* `YIELD_FROM` delegation to generators (forwarding send/throw/close, nested
  delegation, return values, exception delivery at the outer `yield from`) and
  to lists (snapshot iteration);
* the interaction with `TRY` / `THROW` / `RERAISE`: exceptions are delivered at
  the suspension point, cleanup handlers run on `throw` and `close`, and
  runtime errors (`VMError`, `GeneratorProtocolError`) are never catchable;
* keep all 38 public tests green, and add `tests/test_generators.py` with your
  own regression tests (see `docs/SPEC.md` section 8.4).

Files you may change, import rules, quality limits and the regression-test
requirements are all listed in `docs/SPEC.md` section 8.
