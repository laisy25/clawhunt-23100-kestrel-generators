"""Write evidence/model_trial/<label>/provenance.txt from the recorded artifacts.

Usage::

    python scripts/make_trial_provenance.py --label run-B --trial-started "2026-12-22 18:25:54"

The provenance file records the model identifier source, isolation rules, the
timeline, SHA-256 hashes of the trial's submission files and of the scoring
artifacts, and any honest caveat (for ``run-A-aborted``: the two protected
files that were revised after its workspace copy).  It never invents API
request ids or exact build numbers: the harness does not expose them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
TRIAL_ROOT = EVIDENCE / "model_trial"


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_hashes(root: Path) -> list[tuple[str, str]]:
    """Return sorted ``(relative path, sha256)`` for all files under ``root``."""
    rows: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in {"__pycache__", ".pytest_cache", ".ruff_cache"} for part in path.parts):
            continue
        rows.append((path.relative_to(root).as_posix(), sha256_file(path)))
    return rows


def main() -> int:
    """Write the provenance file for one trial run."""
    parser = argparse.ArgumentParser(description="Write model-trial provenance")
    parser.add_argument("--label", required=True)
    parser.add_argument("--trial-started", required=True, help="local start time, YYYY-MM-DD HH:MM:SS")
    parser.add_argument("--trial-ended", default="", help="local end/abort time if known")
    parser.add_argument("--aborted", action="store_true", help="the run was interrupted by a harness failure")
    parser.add_argument("--abort-note", default="", help="what happened when the run was interrupted")
    parser.add_argument("--baseline-drift", action="store_true", help="two protected files were revised after the copy")
    args = parser.parse_args()

    run_dir = TRIAL_ROOT / args.label
    submission = run_dir / "submission"
    if not (run_dir / "verifier_result.json").is_file():
        raise SystemExit(f"missing {run_dir}/verifier_result.json; score the trial first")
    record = json.loads((run_dir / "verifier_result.json").read_text(encoding="utf-8"))
    changed = json.loads((run_dir / "changed_files.json").read_text(encoding="utf-8"))

    lines: list[str] = [
        f"Strong-model trial provenance - ClawHunt #23100 Kestrel VM generators ({args.label})",
        "=" * 78,
        "",
        "Model identifier (source): the isolated trial workspace was given to a subagent",
        "started with the harness default model.  The session context of coding agents",
        "in this environment declares:",
        "  'You are a coding agent powered by the deepseek-v4.1-flash-agent model.'",
        "This is the same agent model family used for the other model trials in this",
        "delivery series; the harness does NOT expose a per-request API request id, an",
        "exact build string or token usage to the task or to the subagent, so those",
        "cannot be recorded without fabricating them.  No other model family was",
        "available in this environment for a cross-model comparison.",
        "",
        "Isolation: the trial ran in a separate directory containing only a clean copy of",
        "the starter workspace (the same files as harbor/environment/workspace/, plus",
        "docs/SPEC.md and the task statement) and no hidden cases, no reference",
        "solution, no fault table and no verifier.  The subagent was instructed to read",
        "and modify only files inside its workspace and to use no network; it was not",
        "given this conversation or any task-package content outside the starter.",
        "The trial was not run in a hard OS sandbox: the instruction not to read outside",
        "the workspace is a rule of the trial, not an enforced filesystem boundary.",
        "",
        "Prompt: evidence/model_trial/prompt.md (task statement = TASK.md /",
        "harbor/instruction.md).  The trial agent was asked to implement kestrel/**/*.py",
        "and add tests/test_generators.py and to report in its final message.",
        "",
        "Timeline (local time, Asia/Shanghai, 2026-12-22):",
        f"  workspace copied / trial started          : {args.trial_started}",
    ]
    if args.trial_ended:
        lines.append(f"  trial ended / was interrupted             : {args.trial_ended}")
    lines.extend(
        [
            "  scoring artifacts written                 : "
            + str(record.get("generated_at", "")),
            f"  verifier result                           : rubric_score {record['rubric_score']}, "
            f"resolved={record['resolved']}, reward={record['reward']}",
            "",
        ]
    )
    if args.aborted:
        lines.extend(
            [
                "ABORTED RUN - honest record:",
                f"  {args.abort_note}",
                "  No closing report was produced by the trial agent.  The workspace it left",
                "  behind was scored exactly as it stood (implementation files and any new",
                "  tests it had written, nothing else added or repaired).",
                "",
            ]
        )
    if args.baseline_drift:
        lines.extend(
            [
                "BASELINE DRIFT - honest record for this run only:",
                "  The trial workspace was copied before two final edits to the starter: a",
                "  wording/examples revision of docs/SPEC.md (section 5.2 closed-generator",
                "  return-value rule, section 6.1 exhausted-delegate note, section 8.3",
                "  quality wording, fixed worked examples 9.1/9.3/9.5) and a ruff-format pass",
                "  over tests/test_public.py.  The raw trial workspace therefore contained",
                "  earlier revisions of those two protected files; the model did NOT edit",
                "  them.  For scoring, those two files were replaced with the final starter",
                "  baseline in the scored copy (evidence/model_trial/run-A-aborted/",
                "  baseline_drift/ keeps the raw versions; the raw workspace was removed",
                "  during cleanup).  No implementation file was modified for scoring.",
                "",
            ]
        )
    lines.extend(
        [
            "Submission files (relative to the workspace; SHA-256 of the scored copy):",
        ]
    )
    for rel, digest in _tree_hashes(submission):
        lines.append(f"  {digest}  {rel}")
    lines.extend(
        [
            "",
            "Changed vs starter:",
            f"  modified: {', '.join(changed.get('modified', [])) or '(none)'}",
            f"  added   : {', '.join(changed.get('added', [])) or '(none)'}",
            f"  removed : {', '.join(changed.get('removed', [])) or '(none)'}",
            "",
            "Scoring artifacts (SHA-256):",
        ]
    )
    for name in ("verifier_result.json", "verifier_summary.txt", "trial.diff", "changed_files.json"):
        path = run_dir / name
        if path.is_file():
            lines.append(f"  {sha256_file(path)}  {name}")
    lines.extend(
        [
            "",
            "Verifier verdict for this run:",
        ]
    )
    for key, item in record.get("blocking_criteria", {}).items():
        lines.append(f"  {key} {'PASS' if item['ok'] else 'FAIL'}  {item['name']} - {item['detail']}")
    for name, item in record.get("dimensions", {}).items():
        lines.append(f"  {name}: {item['points']} / {item['max']}")
    lines.extend(
        [
            f"  total: {record['rubric_score']} / 100 | resolved={record['resolved']} | reward={record['reward']}",
            "",
            "Limitations:",
            "  * single run of one model family; no second model family was available;",
            "  * the verifier was run on the final workspace only; intermediate states were not scored;",
            "  * run A was interrupted by a harness failure (see above) and produced no report;",
            "  * hidden-case outcomes are scored by this package's verifier, not by the model.",
            "",
        ]
    )
    out = run_dir / "provenance.txt"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
