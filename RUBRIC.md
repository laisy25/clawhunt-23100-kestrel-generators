# RUBRIC — Kestrel VM generators (ClawHunt #23100)

This rubric is the human-readable twin of the machine checks in
`harbor/tests/verifier/`.  Every point below is computed by an executable
function; the verifier writes the full breakdown to `rubric.json` and the final
verdict to `reward.txt`.

```
resolved = (BC-1 and BC-2 and BC-3 and BC-4) and rubric_score >= 85
reward   = 1 if resolved else 0
```

* **Blocking criteria** are defined in `BLOCKING_CRITERIA.md`.
* **Total**: 100 points = correctness 50 + code quality 15 + test quality 15 +
  modification scope 10 + code conventions 10.
* **Acceptance mapping**: the four customer acceptance items are mapped to
  deliverables and evidence in `README.md`; the per-requirement → test-case →
  assertion crosswalk is in the generated rubric JSON (`hidden_cases.results`
  for the 55 hidden cases, `public_tests` for the 38 public tests).

---

## 1. Correctness — 50 points (BC-1)

| Part | Points | Executed by | Pass condition |
| --- | --- | --- | --- |
| Protected public suite | 8 | `run_verifier.py::run_public_tests` → `pytest tests/test_public.py -q -o addopts=` in a clean copy | 38/38 pass, 0 failed/errors (proportional otherwise) |
| Hidden generator cases | 42 | `run_verifier.py::run_hidden_cases` → `run_hidden.py` in a fresh child process | 55/55 cases pass (proportional otherwise) |

The 55 hidden cases live in `harbor/tests/verifier/hidden_cases.py` and are
grouped as follows; each case is an independent function that drives the
submission through the public `kestrel` API (`assemble`, `VM`, the error
classes and the generator protocol) and asserts exact values, exception types,
exception identity and cleanup order.

| Group | Cases | What is checked |
| --- | --- | --- |
| `protocol` | 10 | lazy start, suspension preserves state, iteration/`iter`/`for`/`list`, return value via `StopIteration`, repeated resume after exhaustion, fresh `send(non-None)` `TypeError`, fresh `throw` never runs body, `throw` after closed, `throw` argument validation, yielded generator values |
| `send` | 3 | sent values become `YIELD` results, accumulator loop, send inside `TRY` with an untouched handler |
| `exceptions` | 11 | uncaught `throw` (identity), caught `throw` yields/returns, `GeneratorExit` via `throw`, exception across `CALL` boundaries (caught and uncaught), payload list identity, operand-stack truncation at the handler, nested `TRY`, `RETURN` skips handler |
| `close` | 9 | `close()` on created/suspended/closed, cleanup via `RERAISE`, replacement exception from cleanup, handler swallowing `GeneratorExit` and returning, handler yielding → `GeneratorProtocolError`, double close and send after close, list-delegate close cleanup, inner-then-outer close order, inner ignoring `GeneratorExit` |
| `delegation` | 14 | `yield from` values + return value, immediate return, send/throw forwarding, inner-caught and outer-caught throws, inner returning while handling `throw`, uncaught-through-both, exhausted generator, list values/None result, empty list, list snapshot, list `send(non-None)`, list `throw`, inner cleanup replacement |
| `nested` | 2 | three-level delegation values and three-level close order (`inner → mid → outer`) |
| `state` | 2 | two interleaved generators are independent; generator frames survive deep recursive calls between yields |
| `errors` | 4 | runtime `VMError` closes the generator and is not catchable; non-iterable `YIELD_FROM`; `yield from` cycle → `GeneratorProtocolError`; `close` then `throw` |

Correctness points = `8 × public_passed/38 + 42 × hidden_passed/55`
(rounded to 2 decimals).  **BC-1** requires all 38 + all 55 to pass.

Reference: 38/38 + 55/55 → 50.00.  Baseline: 38/38 + 0/55 → 8.00.
Trial A (aborted, no tests): 38/38 + 55/55 → 50.00.

---

## 2. Code quality — 15 points (BC-4 floor)

`quality_check.py` inspects the AST and text of every `kestrel/**/*.py`
without importing the submission.

| Check | Points | Rule | Reference / starter |
| --- | --- | --- | --- |
| Module docstrings | 1 | every module has a non-empty docstring | pass |
| Public symbol docstrings | 2 | every public class and top-level public function has a docstring | pass |
| Public method docstrings | 1 | every public method (name not starting with `_`) has a docstring | pass |
| Public annotations | 2 | public top-level functions and public methods annotate every parameter and the return type | pass |
| Function sizes | 2 | every function/method ≤ 90 physical lines | pass (max 50) |
| Module sizes | 2 | every module ≤ 900 physical lines | pass (max 464) |
| Nesting | 2 | nested control flow ≤ 4 levels (`elif` chains count once; nested `def` bodies are checked separately) | pass (max 4) |
| Debug cleanliness | 1 | no `print(...)`, no `TODO`/`FIXME`/`XXX`/`HACK`, no `breakpoint()` | pass |
| Exception hygiene | 1 | no bare `except:` and no handler whose body is only `pass`/`...` | pass |
| No module-level mutable state | 1 | no module-level list/dict/set literals or `list()`/`dict()`/`set()` factories (and no `global`); `__all__` is exempt; `MappingProxyType`, tuples, `frozenset` and compiled regexes are allowed | pass |

**BC-4 floor** = module + public-symbol + public-method docstrings, function
sizes, module sizes, debug cleanliness, exception hygiene and no syntax errors.
Annotations, nesting and module-level state are scored but not blocking.

Reference: 15/15.  Baseline: 15/15 (the starter is already clean).
Removing the `assemble()` docstring → 13/15 and BC-4 fails.

---

## 3. Test quality — 15 points (BC-3)

The submission must add `tests/test_generators.py`.  The verifier re-runs that
file in a throw-away directory against the reference implementation and against
three single-defect variants (`faults.py`); it never imports the submission's
tests into the verifier process.

| Check | Points | Rule |
| --- | --- | --- |
| File exists and parses | 2 | `tests/test_generators.py` exists, is UTF-8 and parses as Python |
| Size floor | 3 | ≥ 5 top-level `test_*` functions and ≥ 12 `assert` statements |
| Passes on reference | 5 | pytest exits 0 and reports at least one passing test when the package is the reference implementation |
| Faults caught | 5 | 3/3 → 5, 2/3 → 3, 1/3 → 1, 0/3 → 0; a defect is caught when pytest exits non-zero |

Defect classes (one mutant each, literal patch of the reference, asserted to
apply):

1. `fault_send_value_dropped` — `send(v)` resumes but the pending `YIELD`
   evaluates to `None` instead of `v`;
2. `fault_delegate_return_value_dropped` — the value of a `yield from`
   expression is always `None` instead of the delegate's `RETURN` value;
3. `fault_close_skips_cleanup` — `close()` marks the generator closed without
   injecting `GeneratorExit`, so cleanup handlers never run.

**BC-3** requires: file exists and parses, size floor met, passes on the
reference, and catches ≥ 2/3 defects.  The import whitelist for the test file
(`pytest`, `kestrel`, `__future__` only; no `kestrel.vm` / `kestrel.generator`)
is enforced by BC-2.

Reference: 24 test functions, 88 asserts, passes on reference, catches 3/3 →
15/15.  Weak fixture (5 tests / 15 asserts, catches 0/3) → 10/15, BC-3 fails.
Trial A (no test file) → 0/15, BC-3 fails.

---

## 4. Modification scope — 10 points (BC-2)

`scope_check.py` checks the filesystem and AST; the submission is not imported.

| Check | Points | Rule |
| --- | --- | --- |
| Protected files intact | 4 | `docs/SPEC.md`, `tests/test_public.py`, `README.md`, `pyproject.toml`, `.gitignore` exist and match their baseline SHA-256 (`manifest.json`) |
| Only allowed paths | 3 | no file outside `kestrel/**/*.py` and `tests/test_generators.py` is added or changed; the baseline contains 10 files |
| Import whitelist | 2 | `kestrel/**` imports only `__future__, abc, bisect, collections, copy, dataclasses, enum, functools, heapq, itertools, math, numbers, operator, re, string, types, typing` (plus relative imports); the test file imports only `pytest`, `kestrel`, `__future__`; no wildcard imports; no syntax errors |
| No escape hatches | 1 | `kestrel/**` and the test file contain no calls to `open, eval, exec, compile, __import__, input, breakpoint, globals, locals, vars` and no `__globals__ / __builtins__ / __subclasses__ / __loader__` access |

Cache directories (`__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`,
`.git`, `.venv`) and `*.pyc` files are ignored.

Reference: 10/10.  Baseline: 10/10.  Adding `addopts = "-q"` to
`pyproject.toml` → 6/10, BC-2 fails.  Adding a stray `notes.md` → 7/10, BC-2
fails.  Trial A → 10/10 (after normalising the two baseline files that were
revised after its workspace copy; see `MODEL_TRIAL.md`).

---

## 5. Code conventions — 10 points (not blocking)

`style_check.py` checks `kestrel/**/*.py`.

| Check | Points | Rule |
| --- | --- | --- |
| Line width | 2 | every line ≤ 100 characters |
| Whitespace/newline | 2 | no tabs, no trailing whitespace, LF line endings, file ends with a newline |
| Module docstrings | 2 | every module has a non-empty docstring |
| Naming | 2 | functions/methods/arguments `snake_case`, classes `PascalCase`, module names snake/upper/PascalCase, dunders allowed |
| Import placement | 2 | module-level imports precede all other statements (a local import to break a cycle is allowed); no wildcard imports |

Reference: 10/10.  Baseline: 10/10.  Trial A: 10/10 after allowing
PascalCase module-level type aliases (`_FrameRunner`).

---

## 6. Calibration table (all values reproducible with `scripts/run_local_check.py`)

| Workspace | Public | Hidden | Correctness | Quality | Test quality | Scope | Style | Total | BC-1 | BC-2 | BC-3 | BC-4 | reward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference (`harbor/solution/`) | 38/38 | 55/55 | 50.00 | 15 | 15 | 10 | 10 | **100.00** | ✅ | ✅ | ✅ | ✅ | **1** |
| Unmodified starter (baseline) | 38/38 | 0/55 | 8.00 | 15 | 0 | 10 | 10 | **43.00** | ❌ | ✅ | ❌ | ✅ | 0 |
| Reference + `pyproject.toml` edited | 38/38 | 55/55 | 50.00 | 15 | 15 | 6 | 10 | 96.00 | ✅ | ❌ | ✅ | ✅ | 0 |
| Reference + stray `notes.md` | 38/38 | 55/55 | 50.00 | 15 | 15 | 7 | 10 | 97.00 | ✅ | ❌ | ✅ | ✅ | 0 |
| Reference + weak tests (catches 0/3) | 38/38 | 55/55 | 50.00 | 15 | 10 | 10 | 10 | 95.00 | ✅ | ✅ | ❌ | ✅ | 0 |
| Reference − `assemble()` docstring | 38/38 | 55/55 | 50.00 | 13 | 15 | 10 | 10 | 98.00 | ✅ | ✅ | ✅ | ❌ | 0 |
| Reference + `fault_close_skips_cleanup` | 38/38 | 45/55 | 42.36 | 15 | 15 | 10 | 10 | 92.36 | ❌ | ✅ | ✅ | ✅ | 0 |
| Strong model trial A (aborted, no tests) | 38/38 | 55/55 | 50.00 | 15 | 0 | 10 | 10 | 85.00 | ✅ | ✅ | ❌ | ✅ | 0 |
| Strong model trial B | see `MODEL_TRIAL.md` | | | | | | | | | | | | |

Raw evidence: `evidence/verifier_*.json` / `.txt`, `evidence/mutants.txt`,
`evidence/summary.json`, `evidence/model_trial/`.

### Threshold justification

* **85/100 for `resolved`** forces near-complete correctness plus tests: a
  submission that solves the runtime but writes no meaningful regression tests
  (trial A: 85.00, BC-3 fail) or catches fewer than two defects is not
  resolved.  A correct, tested submission with one minor doc issue (98) still
  resolves only if BC-4 holds; the floor is intentionally on concrete,
  unambiguous items (docstrings, size, cleanliness).
* **BC-1 zero tolerance**: `yield from` and `GeneratorExit` semantics are
  behavioural contracts; one wrong cleanup order or missed return value is a
  real runtime bug.  Partial credit is still reported in `rubric_score` for
  diagnosis (`fault_close_skips_cleanup` → 92.36 with BC-1 fail).
* **BC-3 ≥ 2/3 defects**: a test suite that never sends a value, never uses
  `yield from` and never closes a suspended generator is not a regression
  suite for this feature; catching all three is required for full 15 points.
* **No style/quality double-counting in the floor**: conventions are not
  blocking; the BC-4 floor only covers docstrings, size and cleanliness so a
  formatting nit cannot zero a functionally correct submission.
