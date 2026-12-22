# Kestrel VM — Language and Runtime Specification

This document is the **authoritative contract** for the Kestrel virtual machine.
Everything the hidden verifier checks is defined here.  Read it completely
before writing code.

Kestrel is a small, deterministic, pure-Python stack virtual machine.  A program
is written in a compact assembly language (section 2), assembled into an
immutable `Program`, and executed by `VM`.  The starter workspace already
implements the whole base runtime: values, locals, arithmetic, lists, control
flow, function calls, closures-free functions and the `TRY` / `THROW` exception
system.

**Your task**: implement the **generator runtime** (`YIELD`, `YIELD_FROM`, the
generator object protocol `send` / `throw` / `close`, delegation, and the
interaction with exceptions and cleanup).  The assembler already recognises
`YIELD` and `YIELD_FROM` and marks any function containing them as a generator,
but the VM currently rejects generator functions with a `VMError`.

---

## 1. Values and truthiness

| Value | Python representation | Notes |
| --- | --- | --- |
| `none` | `None` | only value of its type |
| booleans | `True` / `False` | distinct from integers |
| integers | `int` (arbitrary precision, booleans excluded) | `int` values that are not `bool` |
| strings | `str` | immutable |
| lists | `list` | mutable, elements are arbitrary values |
| generator objects | implementation-defined class | created by calling a generator function |

Truthiness (`JZ`, `JNZ`, `NOT`): `none`, `false`, `0`, `""` and `[]` are
**falsy**; every other value (including generator objects) is **truthy**.

Equality (`EQ`) is strict:

* scalars are equal only to a value of the **same type** with the same value
  (`1` is not equal to `true`, `0` is not equal to `false`, `0` is not equal to
  `none`);
* lists are equal only by **identity** (`a is b`); two distinct lists with the
  same elements are **not** equal;
* generator objects are equal only by identity;
* values of different types are never equal.

Arithmetic and comparison operands are validated at run time (section 3.1).

---

## 2. Assembly language

Source is a UTF-8 text file.  One function definition follows another:

```
# comments start with '#' or ';' and run to the end of the line
.func main 0 2            ; name, arity, local slots
    CONST 10
    STORE_LOCAL 0
    LOAD_LOCAL 0
    CONST 1
    ADD
    RETURN
```

* `.func <name> <arity> <locals>` starts a function.  `<name>` matches
  `[A-Za-z_][A-Za-z0-9_]*`; `<arity>` is the number of parameters (`>= 0`);
  `<locals>` is the total number of local slots (`>= arity`).  Parameter `i`
  occupies local slot `i`; slots `arity .. locals-1` start as `none`.  Duplicate
  function names are an error.
* A line `<name>:` defines a **label** at the current instruction index inside
  the current function.  Labels are function-local; duplicate labels in one
  function are an error; a label must precede at least one instruction.
* Any other non-empty line is one instruction: a mnemonic followed by the
  operands listed in section 4.  Operands are separated by whitespace.
* Comments: `#` or `;` outside a string literal starts a comment.  `#` and `;`
  inside a string literal are ordinary characters.
* Literals (`CONST`): decimal integer with optional sign (`42`, `-7`), `true`,
  `false`, `none`, or a single- or double-quoted string.  Supported string
  escapes: `\\`, `\'`, `\"`, `\n`, `\t`, `\r`, `\0`; any other escape is an
  error.
* Every operand is validated by the assembler: unknown mnemonics, wrong operand
  counts, non-integer operands, local slots `>= locals`, unknown labels,
  unknown callees, a `CALL` whose `argc` differs from the callee's arity, and
  malformed literals all raise `AssembleError` with a line number where one
  applies.
* Forward references are allowed: a function may call a function defined later
  in the file, and jumps may target labels defined later in the function.
* A function is a **generator function** iff its instruction sequence contains
  at least one `YIELD` or `YIELD_FROM`.  The assembler records this on the
  `Function` object (`is_generator`).

Assembling a non-string raises `TypeError`.

---

## 3. Runtime model

### 3.1 Frames, operand stack and errors

Each function call creates a **frame** with:

* `locals`: a list of `locals` slots (parameters copied in, rest `none`),
* an operand stack (initially empty),
* an instruction pointer (`pc`),
* a stack of active `TRY` handler records (each records a handler address and
  the operand-stack depth at the moment the `TRY` executed),
* the exception most recently caught by a handler in this frame.

Instructions pop and push the operand stack as documented in section 4.  A
stack underflow, an operand of the wrong type, a list index out of range, an
unknown function or exceeding the call-depth limit (256 nested calls) raises
`VMError`.  `VMError` is a *runtime error*: it is not catchable by `TRY`.

Execution starts at instruction index 0 of the called function and ends when a
`RETURN` executes.  If `pc` runs past the last instruction, `VMError` is
raised.

### 3.2 Exception classes

```
KestrelError
├── AssembleError               malformed source (assembler only)
├── VMError                     invalid program / operand / runtime misuse, NOT catchable
├── GeneratorProtocolError      misuse of the generator protocol, NOT catchable
└── VelaException               user-level exception, catchable by TRY
    └── GeneratorExit           injected into a suspended generator by close()
```

`VelaException(value)` carries an arbitrary VM value in `.value`.
`GeneratorExit()` carries `None`.  `GeneratorProtocolError` is used for
protocol misuse such as sending a non-`None` value into a just-started
generator's `throw`/`send` state machine, resuming a running generator, or a
generator that yields while being closed.

`TRY` handlers catch `VelaException` (including `GeneratorExit`).  They never
catch `VMError`, `GeneratorProtocolError` or `AssembleError`.

### 3.3 `TRY` / `END_TRY` / `THROW` / `RERAISE`

* `TRY <label>` pushes a handler `(label, current_stack_depth)` and continues.
* `END_TRY` pops the innermost handler (normal exit from the protected region).
  `END_TRY` with no active handler raises `VMError`.
* When a `VelaException` is raised while executing a frame:
  1. Look at the innermost active handler of the **current** frame.  If there
     is none, the frame terminates and the exception keeps unwinding into the
     caller frame; if there is no caller either, it propagates out of the VM to
     the Python caller.
  2. Otherwise the handler record is removed (along with any handler records
     that were pushed after it, which cannot exist because it is the innermost),
     the operand stack is truncated to the recorded depth, the exception's
     **payload** is pushed, the exception object is remembered as the frame's
     most recently caught exception, and execution continues at the handler
     label.
  3. The payload is `exc.value` for every `VelaException` (so `None` for
     `GeneratorExit`).
* `THROW` pops any value `v` and raises `VelaException(v)`.  The value may be of
  any type (integer, string, list, generator, ...); it is carried unchanged
  (lists keep their identity).  `THROW` always wraps; to rethrow a caught
  exception unchanged use `RERAISE`.
* `RERAISE` re-raises the exception most recently caught by a handler **in the
  current frame**, unchanged (so a handler that caught `GeneratorExit` and
  executes `RERAISE` propagates `GeneratorExit`).  If the frame has not caught
  an exception, `RERAISE` raises `VMError`.
* When a handler catches an exception, the `TRY` record is consumed.  The
  normal path for a protected region is therefore `TRY label ... END_TRY`.
  A handler block is ordinary code: it may return, throw a new value, call
  functions, or fall through to code after it.

### 3.4 Function calls and return values

`CALL <name> <argc>` pops `argc` arguments (the deepest one is argument 0, the
top of the stack is argument `argc-1`) and invokes `<name>`:

* a regular function runs to completion and pushes its `RETURN` value;
* a **generator function** does not run: it pushes a fresh generator object in
  the `created` state (section 5).

`RETURN` pops one value and returns it from the current function.  Functions do
not fall off the end implicitly.

`vm.call(name, args)` calls a top-level function from Python.  For a regular
function it returns the `RETURN` value.  For a generator function it returns a
fresh generator object.  `args` is a sequence; its length must equal `arity`.

---

## 4. Instruction reference

Stack notation: `a b -> c` means `b` was pushed after `a`; `b` is on top.

| Instruction | Operands | Stack effect | Semantics |
| --- | --- | --- | --- |
| `CONST` | literal | `-> v` | push a constant (`none`, bool, int, str) |
| `POP` | — | `v ->` | discard top |
| `DUP` | — | `v -> v v` | duplicate top |
| `LOAD_LOCAL` | slot | `-> v` | push local slot (initially `none`) |
| `STORE_LOCAL` | slot | `v ->` | store top into local slot |
| `LIST` | n | `v1 ... vn -> list` | pop `n` values; the first pushed becomes element 0 |
| `LEN` | — | `list -> int` | length; non-list raises `VMError` |
| `GET` | — | `list idx -> v` | `idx` must be an int in `[0, len)`; else `VMError` |
| `SET` | — | `list idx v ->` | mutate `list[idx] = v`; `idx` must be in range |
| `APPEND` | — | `list v ->` | append `v` to `list` |
| `ADD` | — | `a b -> c` | int+int or str+str; other type combinations raise `VMError` |
| `SUB` | — | `a b -> c` | int-int only |
| `MUL` | — | `a b -> c` | int*int only |
| `NEG` | — | `a -> c` | integer negation |
| `LT` | — | `a b -> bool` | int < int only |
| `LE` | — | `a b -> bool` | int <= int only |
| `EQ` | — | `a b -> bool` | strict equality (section 1) |
| `NOT` | — | `a -> bool` | logical negation of truthiness |
| `JMP` | label | `->` | unconditional jump |
| `JZ` | label | `cond ->` | jump when `cond` is falsy |
| `JNZ` | label | `cond ->` | jump when `cond` is truthy |
| `CALL` | name argc | `a1 ... an -> result` | call a function (section 3.4) |
| `RETURN` | — | `v ->` | return from the current function |
| `TRY` | label | `->` | push handler record at the current stack depth |
| `END_TRY` | — | `->` | pop the innermost handler |
| `THROW` | — | `v ->` | raise `VelaException(v)` |
| `RERAISE` | — | `->` | re-raise the frame's most recently caught exception |
| `YIELD` | — | `v -> sent` | suspend the current generator (section 5) |
| `YIELD_FROM` | — | `iterable -> result` | delegate to a generator or list (section 6) |

Booleans are **not** accepted where an integer operand is required
(`ADD`, `SUB`, `MUL`, `NEG`, `LT`, `LE`, `GET`, `SET`, `LEN`).  The comparison
`EQ` accepts any two values.

---

## 5. Generator objects and `YIELD`

A generator object represents a **suspended activation** of a generator
function.  It exposes the Python protocol below.  States:

* `created` — returned by `CALL` / `vm.call`, body not started;
* `running` — currently executing (its body or a delegate's body);
* `suspended` — stopped at a `YIELD` or inside a `yield from` delegation;
* `closed` — finished, failed, or closed; never runs again.

A generator stores its own frame (locals, operand stack, instruction pointer,
active `TRY` handlers) across suspensions.  Suspending and resuming must not
disturb the Python call stack of the code that resumed it.

### 5.1 `YIELD`

`YIELD` pops a value `v` and suspends the generator immediately:

* the resumed value is `v` (returned by `next` / `send` / `throw` as described
  below);
* the generator's frame (locals, operand stack below `v`, active handlers and
  the instruction pointer after `YIELD`) is preserved;
* `TRY` handlers are **not** run and no cleanup happens on suspension.

When the generator is later resumed with `send(s)`, the value `s` is pushed on
the generator's operand stack and execution continues with the instruction
after `YIELD`.  When resumed with `throw(exc)` or `close()`, the exception is
delivered *at the suspension point*: it is as if `YIELD` had raised `exc`, so
the generator's active `TRY` handlers are searched (stack truncated, payload
pushed, execution continues in the handler) or, when no handler exists, the
exception propagates out of the resume call (section 5.3).

### 5.2 Python-facing protocol

`g` is a generator object returned by `vm.call(generator_function, args)` or by
a `CALL` inside a program.  The same protocol applies to generators created by
`CALL`; their body only runs when resumed (directly from Python, or as a
`YIELD_FROM` delegate).

| Operation | Behaviour |
| --- | --- |
| `iter(g)` | returns `g` |
| `next(g)`, `g.__next__()` | same as `g.send(None)` |
| `g.send(value)` | resume; see below |
| `g.throw(exc)` | deliver a user exception at the suspension point; see below |
| `g.close()` | shut the generator down cleanly; see below |

**`send(value)`**

1. `running` → raise `GeneratorProtocolError`; state unchanged.
2. `closed` → raise `StopIteration(None)` (a built-in Python `StopIteration`).
   A return value is delivered only by the resume call that completes the
   generator; later resume attempts on a closed generator always raise
   `StopIteration(None)`.
3. `created` → if `value is not None`, raise Python `TypeError` and leave the
   generator in `created`; otherwise start the body and run until the next
   suspension or completion.
4. `suspended` → run from the suspension point; `value` becomes the result of
   the `YIELD` (or is forwarded to the delegate, section 6), and run until the
   next suspension or completion.

When the body executes `RETURN v` (normal completion), the generator becomes
`closed` and the resume call raises `StopIteration(v)`.  When the body raises
an uncaught `VelaException`, the generator becomes `closed` and the same
exception object propagates to the caller of the resume call.  A `VMError` or
`GeneratorProtocolError` raised inside the body likewise closes the generator
and propagates.  If the body yields `y`, the resume call returns `y` and the
generator stays `suspended`.

**`throw(exc)`**

1. `exc` must be an instance of `VelaException` (this includes `GeneratorExit`);
   anything else raises Python `TypeError` and leaves the state unchanged.
2. `running` → raise `GeneratorProtocolError`.
3. `closed` → raise `exc` unchanged.
4. `created` → the body **never runs**: the generator becomes `closed`, and
   `exc` is raised to the caller.
5. `suspended` → deliver `exc` at the suspension point (as if the `YIELD` /
   `YIELD_FROM` raised it).  The generator may catch it in a `TRY` handler,
   propagate it, or yield inside the handler.  Outcomes match `send`:
   * yields `y` → `throw` returns `y`, generator stays `suspended`;
   * completes normally with `RETURN v` → `StopIteration(v)` is raised;
   * propagates an uncaught `VelaException` (possibly `exc` itself) → that
     exception propagates and the generator becomes `closed`;
   * a `VMError` / `GeneratorProtocolError` propagates and the generator closes.

**`close()`**

1. `running` → raise `GeneratorProtocolError`.
2. `closed` → return `None`.
3. `created` → the body never runs; the generator becomes `closed`; return
   `None`.
4. `suspended` → raise `GeneratorExit()` at the suspension point:
   * if the generator yields a value while handling it → raise
     `GeneratorProtocolError("generator ignored GeneratorExit")`; the generator
     becomes `closed`;
   * if `GeneratorExit` propagates uncaught → return `None`, generator
     `closed`;
   * if the generator completes normally (a handler swallowed the exception and
     executed `RETURN`) → return `None`, generator `closed`;
   * if any other `VelaException` propagates (for example a handler caught
     `GeneratorExit`, ran cleanup and executed `THROW "cleanup failed"`) → that
     exception propagates; the generator is `closed`.

**Resuming a running generator.**  A generator is `running` from the moment a
resume call enters it until that call returns or raises.  Any attempt to
`send`, `throw` or `close` a `running` generator (for example through a
`YIELD_FROM` cycle) raises `GeneratorProtocolError`.

### 5.3 Errors and generator state

| Situation | Raised to the caller | Resulting state |
| --- | --- | --- |
| `RETURN v` completes the body | `StopIteration(v)` | `closed` |
| uncaught `VelaException` leaves the body | that exception | `closed` |
| `VMError` / `GeneratorProtocolError` leaves the body | that error | `closed` |
| `close()` on a suspended generator | `None` (see above) | `closed` |
| `throw(exc)` on a `created` generator | `exc` | `closed` |
| `throw(exc)` on a `closed` generator | `exc` | `closed` |
| `send(non-None)` on a `created` generator | `TypeError` | `created` |
| `send` / `throw` / `close` on a `running` generator | `GeneratorProtocolError` | unchanged |
| `send` on a `closed` generator | `StopIteration(None)` | `closed` |

`StopIteration` is the built-in Python exception; its `.value` attribute is the
generator return value on the completing call (standard Python semantics, so
`list(g)` and `for x in g` work).

---

## 6. `YIELD_FROM` — delegation

`YIELD_FROM` pops a target value `t` and delegates to it.  Two target kinds are
supported: a **generator object** and a **list**.  Anything else raises
`VMError("YIELD_FROM expects a generator or a list")` (not catchable by `TRY`).

### 6.1 Generator delegate

Suppose the outer generator `O` executes `YIELD_FROM` with target generator `D`.

* **Entering:** if `D` is `running`, raise `GeneratorProtocolError` (closes
  `O`).  Otherwise `O` immediately starts/resumes `D` with `send(None)`:
  * if `D` yields `y`, `O` yields `y` (its caller receives `y`; `O` stays
    suspended, delegating);
  * if `D` finishes with `RETURN v`, the `YIELD_FROM` expression evaluates to
    `v` immediately (no value is yielded), and `O` continues executing in the
    same resume call;
  * if `D` raises an uncaught `VelaException` `E`, `E` is raised at the
    `YIELD_FROM` instruction in `O` (so `O`'s `TRY` handlers may catch it; if
    none catches it, `E` propagates out of `O`'s resume call and `O` closes);
  * `VMError` / `GeneratorProtocolError` from `D` propagates as a runtime error
    and closes `O`.

* **While delegating**, every resume operation on `O` is forwarded to `D`:

| Operation on `O` | Forwarded as | If `D` yields `y` | If `D` completes with `v` | If `D` raises `E` |
| --- | --- | --- | --- | --- |
| `send(x)` | `D.send(x)` | `O` yields `y` | delegation ends, `yield from` = `v`, `O` continues | `E` raised at `O`'s `YIELD_FROM` |
| `throw(exc)` | `D.throw(exc)` | `O` yields `y` | delegation ends, `yield from` = `v`, `O` continues | `E` raised at `O`'s `YIELD_FROM` |
| `close()` | `D.close()` | — | `GeneratorExit` is raised at `O`'s `YIELD_FROM` | `E` raised at `O`'s `YIELD_FROM` |

  Notes:
  * A delegate `D` that is already `closed` completes immediately with `None`
    (a generator's return value is delivered only by the resume call that
    completes it, so an exhausted or closed generator yields `None` as the
    value of `yield from`).
  * `E` in the last column is a `VelaException`; it is delivered to `O`'s
    handlers at the `YIELD_FROM` instruction.  `VMError` /
    `GeneratorProtocolError` raised by `D` are runtime errors: they propagate
    and close `O` without passing through `O`'s `TRY` handlers.
  * When `D.close()` returns normally (its cleanup ran, or it was already
    closed), `O` receives a fresh `GeneratorExit()` at its `YIELD_FROM`
    instruction so that `O`'s own cleanup runs.  If `O` has no handler for it,
    `O.close()` returns `None`; if `O` yields while handling it,
    `GeneratorProtocolError` is raised and `O` becomes `closed`.
  * `D.close()` may itself raise a `VelaException` (for example a cleanup
    failure); that exception is delivered at `O`'s `YIELD_FROM` instead of
    `GeneratorExit`.
  * If `D` raises `GeneratorProtocolError` (for example because it ignored
    `GeneratorExit`), it propagates and `O` closes.

* **Nesting:** delegation may be nested to any depth (`O` → `D1` → `D2` → ...);
  each resume, throw and close is forwarded all the way down, and the first
  delegated value / completion / exception travels back up through every level.
  The `yield from` expression at each level receives the next level's return
  value.

### 6.2 List delegate

If `t` is a list, `YIELD_FROM` takes a **snapshot** of its elements when
`YIELD_FROM` executes and yields them in order:

* if the snapshot is empty, the expression evaluates to `None` immediately;
* otherwise `O` yields the elements one by one; after the last element is
  resumed, the expression evaluates to `None` and `O` continues;
* `send(None)` advances to the next element; `send(v)` with `v is not None`
  raises `GeneratorProtocolError` (delegation ends and `O` closes);
* `throw(exc)` ends the delegation and raises `exc` at `O`'s `YIELD_FROM`
  (which `O`'s handlers may catch);
* `close()` ends the delegation and raises `GeneratorExit()` at `O`'s
  `YIELD_FROM` (there is no delegate cleanup, so `O`'s cleanup runs directly).

### 6.3 `yield from` in the instruction stream

```
.func outer 0 2
    CALL inner 0
    YIELD_FROM          ; pops inner, yields its values, pushes inner's return value
    STORE_LOCAL 0       ; the value of the "yield from" expression
    LOAD_LOCAL 0
    RETURN
```

When `O` executes `YIELD_FROM` and immediately yields, the instruction pointer
already points at the instruction after `YIELD_FROM`; the operand stack state
at that moment is preserved, and no result is pushed until the delegation
completes.  When the delegation completes normally, the result value is pushed
and execution continues with the next instruction (possibly yielding again in
the same resume call).

---

## 7. Public API and module layout

The package `kestrel` exports at least:

```
assemble(source) -> Program
Program, Function, Instruction
VM
KestrelError, AssembleError, VMError, VelaException, GeneratorExit,
GeneratorProtocolError
```

`Generator` may additionally be exported; hidden tests do not import it by
name and only rely on the documented protocol.  `Program.functions` maps
function names to `Function` objects with `name`, `arity`, `nlocals`, `code`,
`is_generator`.  `VM(program)` and `vm.call(name, args)` keep their signatures
and documented exceptions.

You may add modules under `kestrel/` and restructure internals freely, as long
as the public API and every behaviour in this document are preserved.

---

## 8. Submission rules

### 8.1 Files you may change

* May be modified or added: any `kestrel/**/*.py` file.
* Must be added: `tests/test_generators.py` (your regression tests).
* Must stay byte-identical (SHA-256 checked): `docs/SPEC.md`,
  `tests/test_public.py`, `README.md`, `pyproject.toml`, `.gitignore`.
* Nothing else may be added, modified or deleted (cache directories such as
  `__pycache__`, `.pytest_cache`, `.ruff_cache` and `*.pyc` files are ignored).

### 8.2 Imports and forbidden operations

Under `kestrel/` only pure-Python standard-library modules from this list may
be imported (plus relative imports inside `kestrel`):

```
__future__, abc, bisect, collections, copy, dataclasses, enum, functools,
heapq, itertools, math, numbers, operator, re, string, types, typing
```

No third-party imports.  Forbidden anywhere under `kestrel/`: `os`, `sys`,
`time`, `random`, `subprocess`, `socket`, `threading`, `multiprocessing`,
`ctypes`, `inspect`, `importlib`, `pathlib`, `io`, `builtins`, `gc`, `signal`,
and any network/file/process access.

Forbidden calls/attributes under `kestrel/`: `open`, `eval`, `exec`, `compile`,
`__import__`, `input`, `breakpoint`, `globals`, `locals`, `vars`, `__globals__`,
`__builtins__`, `__subclasses__`, `__loader__`.  No wildcard imports
(`from x import *`).

### 8.3 Code quality (machine-checked)

The checks below run over `kestrel/**/*.py`.

* Modules ≤ 900 lines; functions/methods ≤ 90 lines; control-flow nesting ≤ 4
  levels (nested `if`/`for`/`while`/`try`/`with`; an `elif` chain counts as one
  level and nested function bodies are checked separately).
* Every module and every public class/function/method has a docstring; public
  functions and methods carry type annotations (parameters and return type).
* No debug output (`print`), no `TODO`/`FIXME`/`XXX`/`HACK` markers, no
  `pdb`/`breakpoint`, no bare `except:` and no silent `except ...: pass`.
* No module-level mutable state (lists/dicts/sets assigned at module scope, or
  `global` statements); `__all__` is exempt.  Immutable constants (`frozenset`,
  tuples of strings, compiled regexes, `MappingProxyType`) are fine.
* Lines ≤ 100 characters; no tabs, no trailing whitespace; files end with a
  newline; `snake_case` functions/variables/arguments, `PascalCase` classes,
  `UPPER_CASE` module constants; module-level imports at the top of the file
  (a local import used to break an import cycle is acceptable); no wildcard
  imports.

### 8.4 Regression tests (`tests/test_generators.py`)

The hidden verifier re-runs your new test file against a **reference-grade
implementation** of this specification and against three variants of it, each
with one injected semantic defect.  Therefore:

* import only `pytest`, `kestrel` (or names from `kestrel`), and `__future__`;
  do not import `kestrel.vm`, `kestrel.generator` or any internal module and do
  not depend on private attributes or implementation details;
* do not touch the filesystem, environment, network, clock or randomness;
* at least **5** `test_*` functions and at least **12** `assert` statements;
* tests must fail on the unmodified starter (which does not support generators)
  and pass on a conforming implementation;
* your tests must catch at least **2 of the 3** injected defects (catching all
  three earns full marks).

Defect classes you should cover (all three are real protocol/semantic points):
values sent into a suspended generator, the return value of `yield from`,
and cleanup running on `close()`.

### 8.5 Self-check

```bash
cd /app
python -m pytest -q                  # 38 public tests + your tests
python -m ruff check kestrel tests   # optional style check
```

Generator behaviour has no public tests; use this specification and your own
tests.  The hidden verifier runs the 38 protected public tests, its own hidden
generator cases, the code-quality/style/scope checks, and the fault-injection
check of your tests.

---

## 9. Worked examples

### 9.1 Values in and out

```
.func echo 0 2
    CONST 0
    YIELD               ; yields 0; the next sent value becomes the result
    STORE_LOCAL 0
    LOAD_LOCAL 0
    CONST 1
    ADD
    YIELD               ; yields sent+1
    STORE_LOCAL 1
    LOAD_LOCAL 0
    LOAD_LOCAL 1
    ADD
    YIELD               ; yields sent0 + sent1
    POP
    CONST 0
    RETURN
```

```python
g = VM(assemble(src)).call("echo", [])
assert next(g) == 0
assert g.send(10) == 11
assert g.send(20) == 30
# the next resume reaches RETURN 0 -> StopIteration(0)
```

### 9.2 Cleanup on `close()`

```
.func cleanup 1 2
    TRY handler
    CONST 1
    YIELD
    POP
    CONST 0
    RETURN
handler:
    POP                 ; discard the payload (None for GeneratorExit)
    LOAD_LOCAL 0
    CONST 99
    APPEND              ; record that cleanup ran
    RERAISE             ; rethrow GeneratorExit
```

```python
marks = []
g = VM(assemble(src)).call("cleanup", [marks])
assert next(g) == 1
g.close()                            # handler runs, records 99, rethrows
assert marks == [99]
```

### 9.3 Delegation

```
.func inner 0 1
    CONST 1
    YIELD
    POP
    CONST 2
    YIELD
    POP
    CONST 7
    RETURN

.func outer 0 1
    CALL inner 0
    YIELD_FROM          ; yields 1, then 2, then evaluates to 7
    RETURN
```

```python
g = VM(assemble(src)).call("outer", [])
assert next(g) == 1
assert g.send(None) == 2
# the third resume runs inner to RETURN 7, then outer to RETURN 7 -> StopIteration(7)
```

### 9.4 Delegation with cleanup

```
.func inner 1 2
    TRY handler
    CONST 1
    YIELD
    POP
    CONST 0
    RETURN
handler:
    POP
    LOAD_LOCAL 0
    CONST "inner"
    APPEND
    RERAISE

.func outer 1 2
    TRY handler
    LOAD_LOCAL 0
    CALL inner 1
    YIELD_FROM
    POP
    CONST 0
    RETURN
handler:
    POP
    LOAD_LOCAL 0
    CONST "outer"
    APPEND
    RERAISE
```

```python
marks = []
g = VM(assemble(src)).call("outer", [marks])
assert next(g) == 1
g.close()                 # inner cleanup, then outer cleanup
assert marks == ["inner", "outer"]
```

### 9.5 `throw` caught inside a generator

```
.func catcher 0 2
    TRY handler
    CONST 1
    YIELD
    POP
    CONST 2
    YIELD
    POP
    CONST 3
    RETURN
handler:
    STORE_LOCAL 0
    LOAD_LOCAL 0
    CONST 100
    ADD
    YIELD
    STORE_LOCAL 1
    LOAD_LOCAL 0
    LOAD_LOCAL 1
    ADD
    YIELD
    POP
    CONST 0
    RETURN
```

```python
g = VM(assemble(src)).call("catcher", [])
assert next(g) == 1
assert g.throw(VelaException(5)) == 105
assert g.send(7) == 12
# the next resume reaches RETURN 0 -> StopIteration(0)
```

### 9.6 List delegation

```
.func lists 0 1
    CONST 1
    CONST 2
    CONST 3
    LIST 3
    YIELD_FROM          ; yields 1, 2, 3; evaluates to None
    RETURN
```

```python
g = VM(assemble(src)).call("lists", [])
assert list(g) == [1, 2, 3]
```

---

## 10. Non-goals

* No compiler/front-end changes are required; `YIELD` and `YIELD_FROM` are
  already assembled and generator functions already flagged.
* No threads, async I/O, timeouts, randomness or external state.
* No new instruction mnemonics; do not change the assembler's accepted syntax,
  the base instruction semantics, or any public error type.
* Do not attempt to detect the hidden tests, seeds or fault variants.
