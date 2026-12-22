# Strong-model trial prompt — ClawHunt #23100 Kestrel VM generators

The following prompt was given verbatim to an isolated subagent (DeepSeek V4.1
Flash agent, harness default `deepseek-v4.1-flash-agent` model) whose working
directory was a clean copy of `harbor/environment/workspace/` containing only
the starter and the task statement.  No reference solution, hidden verifier,
hidden cases, fault variants or evidence were present in or referenced from
that workspace.

---

You are solving an expert-level benchmark task in an isolated workspace.

**Workspace (your working directory):**
`C:\Users\36315\Documents\deepseek-harness\default-workspace\tmp\23100\trial\workspace`

## Trial rules

- Only read and modify files inside this workspace. Do NOT access any path
  outside it (no parent directories, no other deliveries, no web/network).
- No network access, no package installation.
- Time budget: aim to finish within about 30 minutes. Work autonomously; do not
  ask questions.
- Deliverable: modify only `kestrel/**/*.py` and add `tests/test_generators.py`.
  Do NOT modify `docs/SPEC.md`, `tests/test_public.py`, `README.md`,
  `pyproject.toml` or `.gitignore`, and do NOT create any other files (no
  report or scratch files; put your report in your final message).
- Follow `docs/SPEC.md` section 8 exactly (allowed imports, code quality, test
  requirements).
- Before finishing, run `python -m pytest -q -p no:cacheprovider -p no:asyncio`
  and `python -m ruff check kestrel tests`.

Read `README.md` and `docs/SPEC.md` completely first.  Then implement generator
support in the Kestrel VM: suspension/resumption (`YIELD`), the generator object
protocol (`send` / `throw` / `close`, return values, `GeneratorExit`,
`GeneratorProtocolError`, reentrancy), `YIELD_FROM` delegation to generators and
lists, and the interaction with `TRY` / `THROW` / `RERAISE`.  Add
`tests/test_generators.py`.

## Task statement

# Kestrel VM — Generators, Delegation and Exception-Safe Closing

## Context

`/app` contains **Kestrel**, a small deterministic stack-based bytecode virtual
machine written in pure Python.  The base runtime is complete and its 38
acceptance tests pass: values, locals, arithmetic, lists, branches, recursive
function calls, and the `TRY` / `END_TRY` / `THROW` / `RERAISE` exception
system.  The assembler already recognises `YIELD` and `YIELD_FROM` and marks a
function containing them as a **generator function**, but the generator
runtime is missing: calling a generator function raises `VMError`, and the VM
rejects `YIELD` / `YIELD_FROM`.

**Your task**: implement the generator runtime described in **`docs/SPEC.md`
sections 5 and 6** (authoritative), ending with the generator object protocol,
`yield from` delegation, and the interaction with `TRY` / `THROW` / cleanup.

1. **Suspension.**  A generator function call returns a lazy generator object
   without running the body.  The first `next` / `send(None)` starts it.  At
   `YIELD` the generator's frame (locals, operand stack, active `TRY` handlers,
   instruction pointer) is saved; resuming with `send(v)` pushes `v` as the
   value of the `yield` expression and continues.  Suspending and resuming
   must not disturb the call stack of whoever resumed the generator.
2. **Protocol.**  `next(g)`, `g.send(v)`, `g.throw(exc)`, `g.close()`, and
   iteration (`iter(g)` returns `g`, so `list(g)` / `for` work).  Normal
   completion raises `StopIteration(return_value)`; uncaught user exceptions
   propagate unchanged; `send(non-None)` on a fresh generator is a `TypeError`;
   `throw` must receive a `VelaException`; misuse while a generator is running,
   and yielding after `GeneratorExit`, raise `GeneratorProtocolError`.
3. **Exceptions at the suspension point.**  `throw(exc)` and `close()` behave
   as if the suspended `YIELD` / `YIELD_FROM` had raised the exception: the
   generator's `TRY` handlers are searched, the operand stack is truncated to
   the handler's depth, the payload is pushed, and `RERAISE` rethrows the
   original exception unchanged.  `close()` injects `GeneratorExit` and returns
   `None` when the generator exits cleanly; a handler may then rethrow a
   different user exception, which must propagate.  Runtime errors (`VMError`,
   `GeneratorProtocolError`) are **not** catchable by `TRY`.
4. **Delegation (`YIELD_FROM`).**  Delegate to a generator (forwarding `send`,
   `throw`, `close`, starting the delegate with `send(None)`, returning the
   delegate's `RETURN` value as the value of the `yield from` expression,
   delivering uncaught user exceptions at the outer `yield from`, running the
   outer cleanup after the delegate's cleanup on `close`), nested to any depth;
   or delegate to a list (snapshot elements, expression value `None`,
   `send(non-None)` is a protocol error, `throw`/`close` are delivered at the
   outer `yield from`).  A `yield from` cycle into a running generator is a
   `GeneratorProtocolError`.
5. **Regression tests.**  Add `tests/test_generators.py` covering the feature
   through the public API only (see `docs/SPEC.md` section 8.4).  The hidden
   verifier re-runs your tests against a reference implementation and three
   single-defect variants; your tests must pass on the reference and catch at
   least 2 of the 3 defects.

## Acceptance

The hidden verifier runs **only through the public API exported from
`kestrel`** (`assemble`, `VM`, `Program`, `Function`, and the error classes; a
generator object is exercised through `next` / `send` / `throw` / `close` /
iteration).  It checks:

* the 38 protected public tests stay green (base runtime and assembler
  unchanged);
* hidden generator cases across protocol/state, suspension and resumption,
  send values, exceptions at the suspension point, cleanup on `throw` /
  `close`, `yield from` to generators and lists, nested delegation, reentrancy
  and error handling;
* modification scope and import/escape-call rules;
* code quality (docstrings, size, nesting, cleanliness, no global state) and
  code conventions;
* test quality (your tests pass on the reference implementation, fail on the
  unsupported starter, meet the size floor, and catch injected defects).

| Dimension | Points | Gate |
| --- | --- | --- |
| Functional correctness (38 public + hidden generator cases) | 50 | BC-1: all must pass |
| Code quality (docstrings, size, nesting, cleanliness, no global state) | 15 | BC-4 floor |
| Test quality (passes on reference, catches ≥2/3 faults, size floor) | 15 | BC-3 |
| Modification scope (protected files, allowed paths, imports, escape calls) | 10 | BC-2 |
| Code conventions (line length, naming, imports, whitespace) | 10 | — |

`resolved = true` (reward 1) requires all four blocking criteria and a total
score ≥ 85/100.  The exact scoring functions, thresholds, quality limits and
the full generator contract are in `RUBRIC.md`, `BLOCKING_CRITERIA.md` and
`docs/SPEC.md`.

## Rules

* **Do not** change `docs/SPEC.md`, `tests/test_public.py`, `README.md`,
  `pyproject.toml`, or `.gitignore` (SHA-256 checked), and do not add files
  other than `kestrel/**/*.py` and `tests/test_generators.py`.
* Under `kestrel/`, only the standard-library modules listed in
  `docs/SPEC.md` section 8.2 may be imported; no file, network, process,
  clock or randomness access; no `eval`/`exec`/`compile`/`open`; no wildcard
  imports.
* `tests/test_generators.py` must import only `pytest`, `kestrel` and
  `__future__`; it is re-run against a different conforming implementation, so
  do not import internal modules or private helpers.
* Code quality and style limits are enforced mechanically: lines ≤ 100 chars,
  functions ≤ 90 lines, modules ≤ 900 lines, nesting ≤ 4, module and public
  docstrings, type annotations on public functions/methods, no debug prints or
  `TODO` markers, no bare `except:` or silent `except: pass`, no module-level
  mutable state.
* The runtime is single-threaded and deterministic; no wall-clock time or
  randomness.

## Environment and commands

```bash
cd /app
python -m pytest -q                  # 38 public tests + your tests/test_generators.py
python -m ruff check kestrel tests   # optional style check (ruff config in pyproject.toml)
```

Python >= 3.10, pytest 9.2.0; no third-party runtime dependencies; no network.
The same commands run on this machine without Docker.

## Final answer

Report concisely: what you implemented (files and approach), test results
(pytest counts, ruff), anything unfinished or uncertain, and elapsed time.
