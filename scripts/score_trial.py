"""Score an isolated strong-model trial workspace with the hidden verifier.

Usage::

    python scripts/score_trial.py --submission <trial workspace> --label run-A

The script copies the final trial workspace to
``evidence/model_trial/<label>/submission/`` (the exact state the trial left
behind, caches stripped), produces a unified diff against the starter
workspace, runs the hidden verifier on the copy and writes
``verifier_result.json``, ``verifier_summary.txt`` and ``changed_files.json``.
The trial workspace itself is not modified.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "harbor" / "environment" / "workspace"
VERIFIER = ROOT / "harbor" / "tests" / "verifier"
EVIDENCE = ROOT / "evidence"


def _hidden_flags() -> dict:
    """Return subprocess flags that hide console windows on Windows."""
    if os.name != "nt":
        return {}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    return {"creationflags": 0x00000200 | 0x08000000, "startupinfo": startup}


def _env() -> dict:
    """Environment for child processes."""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONHASHSEED"] = "0"
    env.pop("PYTHONPATH", None)
    return env


def _clean_copy(source: Path, target: Path) -> None:
    """Copy a workspace, skipping caches and bytecode."""
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns(
            "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "*.pyc", "*.pyo", ".git"
        ),
    )


def _files(root: Path) -> list[str]:
    """Return sorted relative POSIX paths of a workspace."""
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and not any(
            part in {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".git"}
            for part in path.relative_to(root).parts
        )
        and path.suffix not in (".pyc", ".pyo")
    )


def main() -> int:
    """Copy, diff and score one trial workspace."""
    parser = argparse.ArgumentParser(description="Score a Kestrel model-trial workspace")
    parser.add_argument("--submission", required=True, help="trial workspace root")
    parser.add_argument("--label", required=True, help="label such as run-A")
    parser.add_argument(
        "--out-dir", default="", help="output directory (default evidence/model_trial/<label>)"
    )
    args = parser.parse_args()

    source = Path(args.submission).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else EVIDENCE / "model_trial" / args.label
    submission = out_dir / "submission"
    if submission.exists():
        shutil.rmtree(submission)
    out_dir.mkdir(parents=True, exist_ok=True)
    _clean_copy(source, submission)

    starter_files = set(_files(WORKSPACE))
    trial_files = set(_files(submission))
    changed = sorted(
        rel
        for rel in starter_files & trial_files
        if (WORKSPACE / rel).read_bytes() != (submission / rel).read_bytes()
    )
    added = sorted(trial_files - starter_files)
    removed = sorted(starter_files - trial_files)
    changed_info = {
        "label": args.label,
        "scored_at": datetime.now().isoformat(timespec="seconds"),
        "modified": changed,
        "added": added,
        "removed": removed,
    }
    (out_dir / "changed_files.json").write_text(
        json.dumps(changed_info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

    diff_lines: list[str] = []
    for rel in changed + added:
        old = (WORKSPACE / rel).read_text(encoding="utf-8", errors="replace") if rel in starter_files else ""
        new = (submission / rel).read_text(encoding="utf-8", errors="replace")
        diff_lines.extend(
            difflib.unified_diff(
                old.splitlines(keepends=True),
                new.splitlines(keepends=True),
                fromfile=f"a/{rel}" if rel in starter_files else "/dev/null",
                tofile=f"b/{rel}",
            )
        )
    (out_dir / "trial.diff").write_text("".join(diff_lines), encoding="utf-8")

    result_path = out_dir / "verifier_result.json"
    reward_dir = out_dir / "reward"
    completed = subprocess.run(
        [
            sys.executable,
            str(VERIFIER / "run_verifier.py"),
            "--submission",
            str(submission),
            "--out",
            str(result_path),
            "--reward-dir",
            str(reward_dir),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        env=_env(),
        **_hidden_flags(),
    )
    summary = (completed.stdout or "") + (completed.stderr or "")
    (out_dir / "verifier_summary.txt").write_text(
        f"# ClawHunt #23100 verifier on model trial {args.label}\n"
        f"# scored_at: {datetime.now().isoformat(timespec='seconds')}\n"
        f"# submission: {submission}\n\n{summary.strip()}\n",
        encoding="utf-8",
    )
    print(f"[{args.label}] modified={len(changed)} added={len(added)} removed={len(removed)}")
    print(summary.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
