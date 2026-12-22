# Model-trial artifacts — ClawHunt #23100 Kestrel VM generators

This directory is the primary evidence for customer acceptance item 3
("附至少一个主流强模型试做结果（输出与判分）").  Two real trials were run with
the DeepSeek V4.1 Flash agent on an isolated copy of the starter workspace;
neither trial had access to the reference solution, hidden cases, fault
variants, verifier or evidence.

| Run | Label | Outcome | Score | BC-1 | BC-2 | BC-3 | BC-4 | reward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | `run-A-aborted` | harness reported the subagent failed at ~15 min; no closing report; implementation was already complete (38/38 public, 55/55 hidden) but no tests had been written | 85.00 | ✅ | ✅ | ❌ | ✅ | 0 |
| B | `run-B` | completed and reported in ~15 minutes; 38/38 public, 55/55 hidden, 27 tests / 119 asserts, 3/3 defects caught | 100.00 | ✅ | ✅ | ✅ | ✅ | **1** |

Each run directory contains:

* `submission/` — the trial's final workspace (caches stripped); this exact copy
  was scored by the hidden verifier;
* `changed_files.json` — files modified/added/removed
  relative to the starter;
* `trial.diff` — unified diff of the trial's implementation + tests against the
  starter;
* `verifier_result.json` / `verifier_summary.txt` — the hidden verifier's
  rubric breakdown and console summary for the unmodified trial workspace;
* `provenance.txt` — model identifier source, isolation rules, timeline,
  SHA-256 of every submission file and scoring artifact, honest caveats;
* `reward/reward.txt` — the verifier's `reward.txt` for the run;
* (run A only) `baseline_drift/` — the two protected files that were revised
  after the run-A workspace had been copied, kept for verification;
* (run A only) `bc3_evidence.txt` — the BC-3 / test-quality record showing the
  "no regression tests" penalty that kept the correct implementation at 85.00
  and reward 0.

`prompt.md` at this level is the exact prompt given to the trial subagents.
`report-A.md` and `report-B.md` hold the model's own report when one exists
(run A produced none); `MODEL_TRIAL.md` at the repository root is the
human-readable analysis.
