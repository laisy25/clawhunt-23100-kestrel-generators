# Documentation and task-content license

Except where noted below, the non-code content of this repository — the task
statement (`TASK.md`, `harbor/instruction.md`), the specification
(`harbor/environment/workspace/docs/SPEC.md`), the rubric and blocking
criteria (`RUBRIC.md`, `BLOCKING_CRITERIA.md`), the model-trial records
(`MODEL_TRIAL.md`, `evidence/model_trial/`), `README.md`,
`SOURCES_AND_LICENSES.md`, and the synthetic task data — is licensed under the
**Creative Commons Attribution 4.0 International License (CC BY 4.0)**,
https://creativecommons.org/licenses/by/4.0/.

You are free to share and adapt this material for any purpose, including
training and evaluating AI models, provided you give appropriate credit
("ClawHunt #23100 — Kestrel VM generators task package, laisy25") and indicate
if changes were made.

## Scope and attribution

* **Code** (`kestrel/` starter and reference solution, public/reference tests,
  verifier, scripts, `identify.py`) is licensed under the **MIT License**
  (`LICENSE`).
* All task content is **original work** created for ClawHunt #23100.  No
  third-party source code, datasets, media, real production data, credentials
  or personal information is included.  See `SOURCES_AND_LICENSES.md`.
* The task was produced for the ClawHunt platform ("客户代发 B6 Frontier Code"
  brief, problem #23100); the platform's rights to evaluate and hand the
  deliverable to its client are governed by the ClawHunt terms.
* Python, pytest and ruff are used as tools only and are not redistributed
  here; the task container installs `pytest==9.2.0` and `ruff==0.17.6` from
  PyPI at image build time (both MIT-licensed).
