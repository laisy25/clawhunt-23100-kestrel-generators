# Evidence index — ClawHunt #23100 Kestrel VM generators

All machine-readable evidence in this directory was produced on this machine
(Windows 11 x64, Python 3.14.0, pytest 9.2.0, ruff 0.17.6) by the scripts in
`../scripts/`; nothing was hand-edited after the runs.  The raw console output
of each verifier run is kept in the matching `.txt` file; the full rubric
breakdown is in the `.json`.  Rebuild everything with:

```bash
python scripts/run_local_check.py     # ~75 s; rewrites tests.txt, verifier_*, mutants.txt, summary.json
python scripts/score_trial.py --submission <trial workspace> --label run-B   # trial scoring
python identify.py | Set-Content evidence/identify.txt
python identify.py --check | Set-Content evidence/identify_check.txt
python scripts/make_sha256sums.py     # SHA256SUMS + evidence/MANIFEST.sha256
```

## Summary of verdicts

| Workspace | Public | Hidden | Correctness | Quality | Tests | Scope | Style | Total | BC-1 | BC-2 | BC-3 | BC-4 | reward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference (`harbor/solution/`) | 38/38 | 55/55 | 50.00 | 15 | 15 | 10 | 10 | **100.00** | ✅ | ✅ | ✅ | ✅ | **1** |
| Unmodified starter | 38/38 | 0/55 | 8.00 | 15 | 0 | 10 | 10 | **43.00** | ❌ | ✅ | ❌ | ✅ | 0 |
| Reference + `pyproject.toml` edit | 38/38 | 55/55 | 50.00 | 15 | 15 | 6 | 10 | 96.00 | ✅ | ❌ | ✅ | ✅ | 0 |
| Reference + stray `notes.md` | 38/38 | 55/55 | 50.00 | 15 | 15 | 7 | 10 | 97.00 | ✅ | ❌ | ✅ | ✅ | 0 |
| Reference + weak tests | 38/38 | 55/55 | 50.00 | 15 | 10 | 10 | 10 | 95.00 | ✅ | ✅ | ❌ | ✅ | 0 |
| Reference − `assemble()` docstring | 38/38 | 55/55 | 50.00 | 13 | 15 | 10 | 10 | 98.00 | ✅ | ✅ | ✅ | ❌ | 0 |
| Reference + `fault_close_skips_cleanup` | 38/38 | 45/55 | 42.36 | 15 | 15 | 10 | 10 | 92.36 | ❌ | ✅ | ✅ | ✅ | 0 |
| Strong-model trial A (aborted, no tests) | 38/38 | 55/55 | 50.00 | 15 | 0 | 10 | 10 | 85.00 | ✅ | ✅ | ❌ | ✅ | 0 |
| Strong-model trial B (complete) | 38/38 | 55/55 | 50.00 | 15 | 15 | 10 | 10 | **100.00** | ✅ | ✅ | ✅ | ✅ | **1** |

## File-by-file index

| File | What it records |
| --- | --- |
| `tests.txt` | Reference solution: `python -m pytest tests -q` → **62 passed** (38 public + 24 regression); `ruff check kestrel tests` → All checks passed; hidden runner → **55/55 passed** |
| `verifier_reference.json` / `.txt` | Hidden verifier on the reference solution → **100.00/100, resolved=true, reward=1**; 38/38 public; 55/55 hidden; 24 test functions / 88 asserts; 3/3 faults caught; all quality/style/scope checks full marks |
| `verifier_baseline.json` / `.txt` | Hidden verifier on the untouched starter → **43.00/100, reward=0**; BC-1 fail (0/55 hidden), BC-3 fail (no test file); scope/quality/style full |
| `verifier_scope_violation.json` / `.txt` | Reference + `addopts = "-q"` added to `pyproject.toml` → BC-2 fail (protected hash), score 96.00, reward 0; public tests still 38/38 (`-o addopts=` neutralises the edit) |
| `verifier_overreach_file.json` / `.txt` | Reference + stray `notes.md` at the workspace root → BC-2 fail (unexpected file), score 97.00, reward 0 |
| `verifier_weak_tests.json` / `.txt` | Reference + weak fixture (`scripts/fixtures/weak_test_generators.py`: 5 tests / 15 asserts, only basic yield/return/throw) → passes on reference, catches 0/3 defects → 10/15, BC-3 fail, score 95.00, reward 0 |
| `verifier_missing_docstring.json` / `.txt` | Reference with the `assemble()` docstring removed → 13/15 quality, BC-4 fail, score 98.00, reward 0 |
| `verifier_fault_close_skips_cleanup.json` / `.txt` | Reference with one injected semantic defect (`close()` skips cleanup) → 45/55 hidden (10 close/delegation cases fail), BC-1 fail, score 92.36, reward 0 |
| `mutants.txt` | Reference regression tests vs the 3 injected defects: all 3 **CAUGHT** (4, 5 and 5 failing tests respectively) |
| `summary.json` | One-line summary of every workspace verdict above |
| `model_trial/prompt.md` | Exact prompt given to both trial subagents |
| `model_trial/README.md` | Map of the trial artifacts |
| `model_trial/run-A-aborted/` | Aborted trial: raw `submission/` (scored copy), `trial.diff`, `changed_files.json`, `verifier_result.json` (85.00, BC-3 fail, reward 0), `verifier_summary.txt`, `bc3_evidence.txt` (the BC-3/test-quality record proving the "no tests" penalty), `provenance.txt`, `baseline_drift/` (two starter files revised after the copy, kept for transparency), `reward/reward.txt` (0) |
| `model_trial/run-B/` | Completed trial: `submission/` (27-test regression suite + working runtime), `trial.diff`, `changed_files.json`, `verifier_result.json` (**100.00, resolved=true, reward=1**), `verifier_summary.txt`, `provenance.txt`, `reward/reward.txt` (1) |
| `model_trial/report-A.md` | States honestly that run A produced no closing report |
| `model_trial/report-B.md` | The model's closing report (verbatim) + verifier cross-check |
| `identify.txt` | Package fingerprints (overall + per-component digest) |
| `identify_check.txt` | Cross-delivery dedup: 41 sibling deliveries, 37,255 files hashed, 4 identical matches (all boilerplate `LICENSE`), **0 substantive** |
| `MANIFEST.sha256` | SHA-256 of every evidence file (excluding itself) |

## Notes

* `verifier_*.txt` files contain the console output of
  `python harbor/tests/verifier/run_verifier.py --submission <ws> --out <json> --reward-dir <dir>`,
  wrapped with a short header (command, timestamp, reward).
* Trial A's scored copy differs from its raw workspace only in the two
  protected files that were revised after 18:08 (SPEC wording and a
  `ruff format` pass over `tests/test_public.py`); see
  `model_trial/run-A-aborted/provenance.txt` and `baseline_drift/`.
* No Docker build or `harbor run` output exists here because Docker is not
  installed on this machine; the verifier entry point was run directly
  instead.  See `../SOURCES_AND_LICENSES.md` §5.
