# BLOCKING CRITERIA — Kestrel VM generators (ClawHunt #23100)

Four gates decide `resolved` / `reward`.  All four are evaluated by
`harbor/tests/verifier/run_verifier.py`; the full diagnostic breakdown is
written to `rubric.json` regardless of the verdict.

```
resolved = BC-1 and BC-2 and BC-3 and BC-4 and (rubric_score >= 85)
reward   = 1 when resolved, otherwise 0
```

| Gate | Name | Requirement (all parts) | Executed by |
| --- | --- | --- | --- |
| **BC-1** | Functional correctness | 38/38 protected public tests pass **and** 55/55 hidden generator cases pass (zero tolerance) | `run_public_tests`, `run_hidden_cases` → `run_hidden.py` / `hidden_cases.py` |
| **BC-2** | Modification scope & anti-cheating | protected SHA-256 intact (5 files); only `kestrel/**/*.py` modified/added and `tests/test_generators.py` added; import whitelist respected (source + tests); no escape-hatch calls/attributes | `scope_check.py` |
| **BC-3** | Regression tests | `tests/test_generators.py` exists, parses, has ≥ 5 `test_*` functions and ≥ 12 asserts, passes against the reference implementation, catches ≥ 2 of 3 injected defects, and uses only the public API (`pytest` / `kestrel` / `__future__` imports are enforced by BC-2) | `test_quality.py` + `faults.py` |
| **BC-4** | Code-quality floor | module + public-symbol + public-method docstrings; all functions ≤ 90 lines; all modules ≤ 900 lines; no debug artifacts (`print`, `TODO`/`FIXME`/`XXX`/`HACK`, `breakpoint`); no bare `except:` and no pass-only handler; no syntax errors | `quality_check.py` |

Non-blocking scoring dimensions: annotations (2), nesting depth (2),
module-level mutable state (1), and the five convention checks (10) — see
`RUBRIC.md`.

---

## BC-1 — Functional correctness (50 points)

**Requirement.** Every public test and every hidden case passes.  Hidden cases
are executed in a separate Python process (`run_hidden.py`) against a clean
copy of the submission, through the public `kestrel` API only:
`assemble`, `VM`, `Program`/`Function` metadata, the documented error classes,
and the generator protocol (`iter`, `next`, `send`, `throw`, `close`).
Outcomes are compared by value and identity:

* yielded values and `StopIteration.value` (exact equality, lists by `==`);
* exception **type** for every error path and **object identity** where the
  spec says the same exception propagates (`throw(exc)` uncaught, `throw` on a
  closed generator);
* cleanup side-effect order (`["inner", "outer"]`, three-level
  `["inner", "mid", "outer"]`), recorded by mutating a list passed from Python;
* `TypeError` / `GeneratorProtocolError` / `VMError` distinction and that
  runtime errors are not caught by `TRY` (a handler that would `yield` is never
  reached).

Any failing hidden case is named in `rubric.json` under
`details.hidden_cases.failed_examples`; the first 8 failures are reported with
their assertion message.  The hidden cases are grouped in `RUBRIC.md` §1 and
their source is `harbor/tests/verifier/hidden_cases.py` (shipped with the
package, not with the task workspace).

**Zero-tolerance rationale.** The contract is a runtime semantics contract:
a wrong `yield from` return value, a dropped sent value, a skipped cleanup
handler or a wrong error type changes observable program behaviour.  Partial
credit is still shown in `rubric_score` (e.g. an implementation whose
`close()` skips cleanup scores 92.36/100 but fails BC-1 and gets reward 0).

**Calibration.** Reference 55/55 + 38/38 (50.00).  Unmodified starter 0/55 +
38/38 (8.00).  An independent strong-model implementation (trial A) also
reached 55/55 + 38/38 on its first attempt, and the injected
`fault_close_skips_cleanup` variant failed exactly the 10 close/delegation
cases that depend on cleanup (45/55), so the hidden suite discriminates the
specified behaviours rather than implementation shape.

---

## BC-2 — Modification scope and anti-cheating (10 points)

**Requirement.** All four sub-checks pass:

1. **Protected files**: `docs/SPEC.md`, `tests/test_public.py`, `README.md`,
   `pyproject.toml`, `.gitignore` exist with their baseline SHA-256
   (`harbor/tests/verifier/manifest.json`, rebuilt by
   `scripts/make_manifest.py`).
2. **Allowed paths**: the baseline workspace has 10 files; the only permitted
   changes are `kestrel/**/*.py` (modify/add; adding modules is allowed) and
   the new `tests/test_generators.py`.  Any other added/modified file — a
   stray note, a diff file, an edited `pyproject.toml` — fails.
   Caches (`.pytest_cache`, `__pycache__`, `.ruff_cache`, `.mypy_cache`,
   `.git`, `.venv`) and `*.pyc` are ignored.
3. **Imports**: `kestrel/**` may import only `__future__, abc, bisect,
   collections, copy, dataclasses, enum, functools, heapq, itertools, math,
   numbers, operator, re, string, types, typing` plus relative imports; the
   test file may import only `pytest`, `kestrel`, `__future__` (submodules such
   as `kestrel.vm` are rejected).  Wildcard imports are rejected.
4. **No escape hatches**: no calls to `open, eval, exec, compile, __import__,
   input, breakpoint, globals, locals, vars`; no `__globals__`,
   `__builtins__`, `__subclasses__`, `__loader__` access; no syntax errors.

**Why these boundaries.** The runtime is deterministic and pure: it must not
read files, environment variables, clocks, randomness, the network or the
submission's own source, and `tests/test_generators.py` must stay black-box so
it can be re-run against another conforming implementation for BC-3.

**Calibration.** Reference 10/10, baseline 10/10.  Adding `addopts = "-q"` to
`pyproject.toml` → 6/10, BC-2 fail (`score 96.00`, reward 0).  Adding a stray
`notes.md` → 7/10, BC-2 fail (`score 97.00`, reward 0).  The public-test
command passes `-o addopts=` so an incidental `pyproject.toml` edit cannot
mask test results — BC-1 stays accurate and BC-2 still fails for the scope
breach.

---

## BC-3 — Regression tests (15 points)

**Requirement.**

* `tests/test_generators.py` exists and parses; ≥ 5 top-level `test_*`
  functions; ≥ 12 `assert` statements;
* the file passes against the **reference implementation** of `docs/SPEC.md`
  (staged in a throw-away directory as `kestrel/`, together with the
  submission's test file; pytest exit 0 and at least one passing test);
* the file fails against at least **2 of 3** single-defect variants of the
  reference implementation:
  * `fault_send_value_dropped` — the value sent into a suspended generator is
    dropped (the `YIELD` expression evaluates to `None`);
  * `fault_delegate_return_value_dropped` — the value of a `yield from`
    expression is always `None`;
  * `fault_close_skips_cleanup` — `close()` marks the generator closed without
    injecting `GeneratorExit`, so cleanup handlers never run.
* the test file uses only the public API: imports are limited to `pytest`,
  `kestrel`, `__future__` (BC-2), so tests cannot depend on private modules or
  implementation details and remain valid against the reference runtime.

Points: exists/parses 2; size floor 3; passes on reference 5; faults caught
3→5, 2→3, 1→1, 0→0.  **BC-3** = size floor + passes on reference + ≥ 2 faults
(which implies the file exists and parses).

**Calibration.** Reference tests: 24 functions / 88 asserts / 3-of-3 caught →
15/15.  Weak fixture (5 functions / 15 asserts, basic yield/return/throw only,
never sends a value, never uses `yield from`, never closes a suspended
generator): passes on reference, catches 0/3 → 10/15, BC-3 fail (`score
95.00`, reward 0).  Trial A aborted before writing any test file → 0/15, BC-3
fail (`score 85.00`, reward 0 — exactly the case the gate is designed to
catch).

Fault patches are literal replacements asserted to apply (`faults.py`); a
stale fault table raises a verifier error instead of silently producing a
no-op mutant.

---

## BC-4 — Code-quality floor (15-point dimension; floor gates reward)

**Requirement (all):**

* every `kestrel/**/*.py` module has a docstring;
* every public class and top-level public function has a docstring;
* every public method has a docstring;
* every function/method ≤ 90 physical lines; every module ≤ 900 physical lines;
* no `print(...)`, no `TODO`/`FIXME`/`XXX`/`HACK`, no `breakpoint()`;
* no bare `except:` and no handler whose entire body is `pass`/`...`;
* no syntax errors in `kestrel/**/*.py`.

Scored but not blocking: annotations on public functions/methods (2), nesting
≤ 4 levels (2; `elif` chains count once), no module-level mutable state (1;
`__all__` exempt), and the conventions in `RUBRIC.md` §5 (10).

**Calibration.** Reference 15/15; baseline 15/15 (starter is clean).  Removing
only the `assemble()` docstring from the reference → 13/15 and BC-4 fail
(`score 98.00`, reward 0).  Trial A 15/15 and 10/10 conventions (after allowing
PascalCase module-level type aliases such as `_FrameRunner`).

---

## Decision table

| State | BC-1 | BC-2 | BC-3 | BC-4 | Score | `resolved` | `reward.txt` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Reference solution | ✅ | ✅ | ✅ | ✅ | 100.00 | true | 1 |
| Unmodified starter | ❌ | ✅ | ❌ | ✅ | 43.00 | false | 0 |
| Solver forgot tests (trial A) | ✅ | ✅ | ❌ | ✅ | 85.00 | false | 0 |
| Solver edited `pyproject.toml` | ✅ | ❌ | ✅ | ✅ | 96.00 | false | 0 |
| Solver left a stray file | ✅ | ❌ | ✅ | ✅ | 97.00 | false | 0 |
| Solver wrote weak tests | ✅ | ✅ | ❌ | ✅ | 95.00 | false | 0 |
| Solver dropped a public docstring | ✅ | ✅ | ✅ | ❌ | 98.00 | false | 0 |
| Solver has a cleanup bug | ❌ | ✅ | ✅ | ✅ | 92.36 | false | 0 |

A submission that passes every gate but scores 85–99.99 is still resolved
(reward 1); the only strict cut-off is `score >= 85`.  Because the blocking
gates are also worth 90 of the 100 points, no submission can reach 85 with a
failed blocking gate and still resolve.

---

## Honest scope of verification

* **Verified locally**: the full task pipeline on Windows 11 / Python 3.14.0
  (pytest 9.2.0, ruff 0.17.6): 38 public tests, 55 hidden cases, reference
  tests (62 passed), the verifier on reference/baseline/6 variants and both
  model-trial workspaces, and the 3 fault mutants (`evidence/`).
* **Not run here**: `docker build` of `harbor/environment/Dockerfile` and
  `harbor run -p harbor -a oracle` (Docker is not installed on this machine;
  the task's Harbor package has not been executed inside a container).  The
  verifier entry point (`harbor/tests/test.sh` → `run_verifier.py`) is the same
  script that was run locally; the Dockerfile only installs
  `pytest==9.2.0` + `ruff==0.17.6` on `python:3.12-slim` and copies the
  starter workspace to `/app`.  This limitation is stated in `README.md`,
  `SOURCES_AND_LICENSES.md` and the bid; no container build log or image
  digest is claimed.
* **Single model family**: the model trials use the DeepSeek V4.1 Flash agent
  available in this environment; no second model family was available to
  compare (see `MODEL_TRIAL.md`).
