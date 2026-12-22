# MODEL_TRIAL — strong-model attempts on the Kestrel generator task

This is the human-readable record for customer acceptance item 3 ("附至少一个
主流强模型试做结果（输出与判分）").  Every number below comes from
`evidence/model_trial/<run>/verifier_result.json`, produced by the same hidden
verifier (`harbor/tests/verifier/run_verifier.py`) that grades a real
submission; nothing was adjusted by hand.

## 1. Setup

| Item | Value |
| --- | --- |
| Model | DeepSeek V4.1 Flash agent (harness default model; agent session context: `deepseek-v4.1-flash-agent`) |
| Date | 2026-12-22 (Asia/Shanghai) |
| Environment | Windows 11 x64, Python 3.14.0, pytest 9.2.0, ruff 0.17.6, single core |
| Task given | `harbor/instruction.md` (identical to `TASK.md`) + starter workspace: `README.md`, `docs/SPEC.md`, `tests/test_public.py`, `pyproject.toml`, `kestrel/` (5 modules) |
| Isolation | separate directory containing only the starter + task statement; no hidden cases, reference solution, fault table, verifier or evidence; instructed to stay inside the workspace and use no network |
| Prompt | `evidence/model_trial/prompt.md` (exact text) |
| Time budget | about 30 minutes per run; no step limit was imposed by this package |
| Available models | only the DeepSeek V4.1 Flash family was available in this environment; no second model family could be tested |
| Evaluation | the trial's final workspace is copied verbatim into `submission/` and scored by the hidden verifier; the trial never saw the hidden cases |

Limitations up front (honest): the trial was **not** run in a hard OS sandbox —
"do not read outside the workspace" was a rule of the trial, not an enforced
filesystem boundary; the harness does not expose per-request API request ids or
exact model build strings, so none are claimed; both runs are single attempts
of one model family.

**Model tier.**  The harness session context identifies coding agents in this
environment as `deepseek-v4.1-flash-agent`; it is the strongest agentic model
available on this machine's gateway and the same model family used for the
other B6 model trials and calibration runs recorded in `evidence/`.  No
external leaderboard rank or benchmark score is claimed for it (none was
available offline), and no second model family could be run here for a
cross-model comparison.  The trials should be read as "a mainstream strong
coding agent in this environment", with the limitations stated above.

## 2. Run A — aborted before writing tests (85.00 / 100, reward 0)

**What happened.** The subagent started at 18:08:14 and at about 18:24 the
harness reported `subagent bid-23100/trial-23100 failed before it finished. It
left no closing message.` — no final report exists.  Its workspace shows it had
already written a complete generator runtime:

* modified `kestrel/__init__.py`, `kestrel/assembler.py`, `kestrel/bytecode.py`,
  `kestrel/vm.py`; added `kestrel/generator.py` (294 lines), `kestrel/runtime.py`;
* **not yet written**: `tests/test_generators.py`.

**Scoring the workspace left behind** (`run-A-aborted/verifier_result.json`):

| Dimension | Result |
| --- | --- |
| public tests | 38/38 |
| hidden generator cases | **55/55** |
| correctness | 50.00 / 50 |
| code quality | 15 / 15 |
| test quality | **0 / 15** — no `tests/test_generators.py` |
| modification scope | 10 / 10 |
| code conventions | 10 / 10 |
| **total / resolved / reward** | **85.00 / false / 0** |
| blocking | BC-1 ✅ · BC-2 ✅ · BC-3 ❌ · BC-4 ✅ |

**What it tells us.** (a) The specification is implementable: a second,
independent implementation — different internal design (`_Yield`/`_Resume`
actions, `_FrameRunner`, separate `runtime.py`, `__all__` tuples, own
`MappingProxyType`-free lookup tables) — passed all 38 public and all 55 hidden
cases on its first scoring, which is strong evidence that the hidden suite tests
the documented behaviour rather than the reference's internal shape.  (b) The
task is not "just write a yield": the model did not get to the required
regression tests within ~15 minutes before the harness failure, and under the
package's rubric an untested solution is not resolved — BC-3 caught exactly
that (85.00 with BC-3 fail → reward 0; the exact BC-3/test-quality record is
quoted in `run-A-aborted/bc3_evidence.txt`).

**Honest caveat — baseline drift.** The run-A workspace was copied at 18:08,
before two final edits to the starter: a wording/examples revision of
`docs/SPEC.md` (closed-generator return value, exhausted-delegate note, quality
wording, fixed worked examples 9.1/9.3/9.5) and a `ruff format` pass over
`tests/test_public.py`.  Those two protected files in the raw workspace were
earlier revisions; the model did not edit them.  For scoring, the scored copy
replaces them with the final starter baseline; the raw versions are kept in
`run-A-aborted/baseline_drift/` and the details are in `provenance.txt`.  No
implementation file was touched for scoring.  For reference: against the raw
files the verifier would report BC-2 fail solely because of that drift; the
implementation score is unaffected.

Artifacts: `run-A-aborted/{submission,trial.diff,changed_files.json,
verifier_result.json,verifier_summary.txt,provenance.txt,baseline_drift/}`,
`report-A.md` (states that no model report exists).

## 3. Run B — complete attempt

`run-B` is a second, independent trial launched at 18:25:54 in a fresh copy of
the final starter workspace (identical to `harbor/environment/workspace/`).
It finished at about 18:41 (≈15 minutes) with a closing report
(`report-B.md`).

**Final workspace** (`run-B/submission/`): modified `kestrel/__init__.py` and
`kestrel/vm.py`; added `kestrel/generator.py` and `tests/test_generators.py`
(27 test functions, 119 asserts).  Protected files untouched; no stray files.

**Verifier verdict** (`run-B/verifier_result.json`):

| Dimension | Result |
| --- | --- |
| public tests | 38/38 |
| hidden generator cases | **55/55** |
| code quality | 15/15 |
| test quality | 15/15 — 27 functions / 119 asserts; passes on reference; catches 3/3 defects (send value: 4 failing tests; delegate return value: 5; close cleanup: 7) |
| modification scope | 10/10 |
| code conventions | 10/10 |
| **total / resolved / reward** | **100.00 / true / 1** |
| blocking | BC-1 ✅ · BC-2 ✅ · BC-3 ✅ · BC-4 ✅ |

**Model self-report** (verbatim in `report-B.md`; consistent with the verifier):
65 passed (38 protected + 27 new), `ruff` clean, all six worked examples in
SPEC section 9 checked, all three defect classes covered by its own fault
simulation, all 27 new tests fail on a simulated starter.  Its one stated
limitation is real and acceptable: delegation is forwarded recursively, so
send works to ~320 nested `yield from` levels and close to ~260 before Python's
recursion limit; `SPEC.md` requires no particular depth and the hidden cases
use at most three levels.  The report also notes generator truthiness/identity
tests, which the spec does not require but which are consistent with it.

**What it tells us.** The specification is unambiguous enough that a strong
agent can implement the runtime end-to-end and write mutation-resistant
regression tests in one ~15-minute attempt; a full 100/100 puts this model at
the top of the task's difficulty band.  The gates still bite on realistic
failures (see §4): the same model family produced an untested 85.00 in run A,
and the calibration variants show BC-1..BC-4 each fail independently.

## 4. What the trials show — and what they do not

* **Solvable, but not trivial.** Both runs produced a working generator
  runtime from only `docs/SPEC.md` + the starter; run A took ~15 minutes and
  passed every hidden case but wrote no tests (85.00, BC-3 fail), and run B
  took ~15 minutes and delivered the full package of implementation + 27
  regression tests (100.00, resolved=true).  The difficulty therefore sits in
  the long tail of protocol/delegation/cleanup semantics **and** in the
  discipline of shipping a mutation-resistant test suite and staying inside
  the modification scope; a strong model can reach the top of the band, and
  the four gates still distinguish partial attempts.
* **Gates are discriminative.** Across the calibration variants and the two
  trials the verifier produced distinct, explainable verdicts: missing tests
  (BC-3, 85.00), a bug in cleanup (BC-1, 92.36), a protected-file edit (BC-2,
  96.00), a stray file (BC-2, 97.00), weak tests (BC-3, 95.00), a missing
  public docstring (BC-4, 98.00), and the untouched starter (43.00).  No gate
  was bypassed by a high implementation score.  The two trials bracket the
  outcome: an incomplete attempt (run A) stays unresolved at 85.00, a complete
  attempt (run B) resolves at 100.00.
* **Independent implementations agree with the spec.** Run A's different
  internal design passed 55/55 hidden cases; the hidden suite is therefore not
  over-fitted to the reference implementation's classes or module layout.
* **Limits.** One model family, two attempts (one aborted by the harness);
  no cross-model difficulty curve; runs were not containerised; the hidden
  suites were scored by this package, not by the model's self-report.  The
  model's own self-reported test results are quoted in §3 only where the final
  report exists, and the verifier's numbers take precedence.
