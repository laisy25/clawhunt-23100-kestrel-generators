# Baseline drift for trial run A

The trial workspace for run A was copied at 2026-12-22 18:08:14, before two
final edits to the starter:

* `docs/SPEC.md` was revised at ~18:11-18:21 (closed-generator return-value
  wording in section 5.2, exhausted-delegate note in section 6.1, quality
  wording in 8.3, fixed worked examples 9.1/9.3/9.5);
* `tests/test_public.py` was reformatted by `ruff format` at ~18:17 (string
  quote style only; no test logic changed).

The raw trial workspace therefore held earlier revisions of these two
protected files. The model did not edit them. For scoring, the scored copy
(`../submission/`) has those two files replaced with the final starter
baseline; the raw versions are kept here for verification. No implementation
file was modified for scoring.
