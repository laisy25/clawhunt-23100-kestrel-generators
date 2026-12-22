"""Hidden verifier for the Kestrel generator task (ClawHunt #23100).

Usage::

    python run_verifier.py --submission /app --out /logs/verifier/rubric.json \
        --reward-dir /logs/verifier

The verifier evaluates five dimensions (100 points):

* correctness (50): the 38 protected public tests (8 pts) and 55 hidden
  generator cases (42 pts), executed in isolated child processes;
* code quality (15): AST checks for docstrings, annotations, size, nesting,
  cleanliness and module-level state;
* test quality (15): the submission's ``tests/test_generators.py`` is re-run
  against the reference implementation and three single-defect variants;
* modification scope (10): protected hashes, allowed paths, import whitelist
  and escape hatches;
* conventions (10): line width, whitespace, module docstrings, naming, imports.

Four blocking criteria gate ``resolved``: BC-1 correctness (all public + hidden
cases), BC-2 scope, BC-3 regression tests and BC-4 code-quality floor.  When
all four pass and the total is >= 85, ``resolved`` is true and ``reward.txt``
contains ``1``; otherwise it contains ``0``.  The full score breakdown is
always written to the rubric JSON for diagnosis.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

VERIFIER_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(VERIFIER_DIR))

import hidden_cases  # noqa: E402
import hidden_spec  # noqa: E402
import quality_check  # noqa: E402
import scope_check  # noqa: E402
import style_check  # noqa: E402
import test_quality as test_quality_check  # noqa: E402

IGNORED_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".venv",
        "venv",
    }
)
IGNORED_SUFFIXES = (".pyc", ".pyo")


# ---------------------------------------------------------------------------
# process helpers
# ---------------------------------------------------------------------------


def _hidden_flags() -> dict:
    """Return subprocess flags that hide console windows on Windows."""
    if os.name != "nt":
        return {}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    return {"creationflags": 0x00000200 | 0x08000000, "startupinfo": startup}


def _base_env() -> dict:
    """Environment for child processes: deterministic UTF-8, no user PYTHONPATH."""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONHASHSEED"] = "0"
    env.pop("PYTHONPATH", None)
    return env


def _run(command: list[str], cwd: Path, timeout: int, env: dict | None = None) -> tuple[int, str]:
    """Run ``command`` capturing combined output; return ``(returncode, output)``."""
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env if env is not None else _base_env(),
            **_hidden_flags(),
        )
    except subprocess.TimeoutExpired:
        return 124, f"command timed out after {timeout}s: {' '.join(command[:4])} ..."
    except OSError as exc:
        return 125, f"command could not start: {type(exc).__name__}: {exc}"
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def _copy_workspace(source: Path, target: Path) -> None:
    """Copy a workspace, skipping caches, VCS data and bytecode."""

    def ignore(directory: str, names: list[str]) -> set[str]:
        return {
            name
            for name in names
            if name in IGNORED_DIRS or name.endswith(IGNORED_SUFFIXES) or name in {".DS_Store"}
        }

    shutil.copytree(source, target, ignore=ignore, symlinks=False, dirs_exist_ok=True)


# ---------------------------------------------------------------------------
# public tests
# ---------------------------------------------------------------------------


def run_public_tests(submission: Path, workdir: Path) -> dict:
    """Run the protected public suite against the submission in a clean copy."""
    target = workdir / "public"
    _copy_workspace(submission, target)
    command = [
        sys.executable,
        "-m",
        "pytest",
        "tests/test_public.py",
        "-q",
        "-o",
        "addopts=",
        "-p",
        "no:cacheprovider",
        "-p",
        "no:asyncio",
    ]
    rc, output = _run(command, target, hidden_spec.PUBLIC_TIMEOUT)
    passed_match = re.search(r"(\d+) passed", output)
    failed_match = re.search(r"(\d+) failed", output)
    error_match = re.search(r"(\d+) error", output)
    passed = int(passed_match.group(1)) if passed_match else 0
    failed = int(failed_match.group(1)) if failed_match else 0
    errors = int(error_match.group(1)) if error_match else 0
    expected = hidden_spec.PUBLIC_TESTS_EXPECTED
    ok = rc == 0 and passed == expected and failed == 0 and errors == 0
    return {
        "ok": ok,
        "returncode": rc,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "expected": expected,
        "output_tail": output.strip()[-900:],
    }


# ---------------------------------------------------------------------------
# hidden generator cases
# ---------------------------------------------------------------------------


def run_hidden_cases(submission: Path, workdir: Path) -> dict:
    """Run the hidden generator cases in an isolated child process."""
    target = workdir / "hidden_submission"
    _copy_workspace(submission, target)
    report_path = workdir / "hidden_report.json"
    command = [
        sys.executable,
        str(VERIFIER_DIR / "run_hidden.py"),
        "--submission",
        str(target),
        "--out",
        str(report_path),
    ]
    rc, output = _run(command, workdir, hidden_spec.HIDDEN_TIMEOUT)
    total = len(hidden_cases.CASES)
    report: dict = {"import_error": "", "results": [], "cases": total, "passed": 0}
    if report_path.is_file():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report["import_error"] = f"cannot read hidden report: {type(exc).__name__}: {exc}"
    else:
        report["import_error"] = (
            f"hidden runner produced no report (returncode {rc}): {output.strip()[-400:]}"
        )
    results = report.get("results") or []
    passed = sum(1 for item in results if item.get("ok"))
    errors = [item for item in results if not item.get("ok")]
    return {
        "ok": passed == total and not report.get("import_error") and rc == 0,
        "returncode": rc,
        "cases": total,
        "passed": passed,
        "failed": len(errors),
        "import_error": report.get("import_error", ""),
        "results": results,
        "failed_examples": [
            {"name": item.get("name"), "group": item.get("group"), "error": item.get("error")}
            for item in errors[:8]
        ],
    }


# ---------------------------------------------------------------------------
# evaluation
# ---------------------------------------------------------------------------


def evaluate(submission: Path) -> dict:
    """Evaluate one submission workspace and return the full rubric record."""
    started = time.time()
    started_at = datetime.now(timezone.utc).isoformat()
    with tempfile.TemporaryDirectory(prefix="kestrel-verifier-") as tmp:
        workdir = Path(tmp)
        scope = scope_check.run_scope_check(submission)
        quality = quality_check.run_quality_check(submission)
        style = style_check.run_style_check(submission)
        public = run_public_tests(submission, workdir)
        hidden = run_hidden_cases(submission, workdir)
        test_quality = test_quality_check.run_test_quality(submission)

    total_hidden = hidden["cases"]
    public_points = hidden_spec.PUBLIC_WEIGHT * min(public["passed"], public["expected"]) / (
        public["expected"] or 1
    )
    hidden_points = hidden_spec.HIDDEN_WEIGHT * hidden["passed"] / (total_hidden or 1)
    correctness_points = round(public_points + hidden_points, 2)
    score = round(
        correctness_points
        + quality["points"]
        + test_quality["points"]
        + scope["points"]
        + style["points"],
        2,
    )

    bc1 = bool(public["ok"] and hidden["passed"] == total_hidden and not hidden["import_error"])
    bc2 = bool(scope["ok"])
    bc3 = bool(test_quality["blocking_ok"])
    bc4 = bool(quality["blocking_ok"])
    blocking = {"BC-1": bc1, "BC-2": bc2, "BC-3": bc3, "BC-4": bc4}
    resolved = all(blocking.values()) and score >= hidden_spec.PASS_SCORE
    reward = 1 if resolved else 0

    return {
        "task_id": hidden_spec.TASK_ID,
        "rubric_score": score,
        "resolved": resolved,
        "reward": reward,
        "pass_threshold": hidden_spec.PASS_SCORE,
        "blocking_criteria": {
            "BC-1": {
                "ok": bc1,
                "name": "functional correctness",
                "detail": f"public {public['passed']}/{public['expected']}, "
                f"hidden {hidden['passed']}/{total_hidden}",
            },
            "BC-2": {
                "ok": bc2,
                "name": "modification scope and anti-cheating",
                "detail": "protected hashes, allowed paths, import whitelist, no escape hatches",
            },
            "BC-3": {
                "ok": bc3,
                "name": "regression tests",
                "detail": f"{len(test_quality['test_functions'])} test functions, "
                f"{test_quality['asserts']} asserts, reference pass={test_quality['reference']['passed']}, "
                f"faults caught {test_quality['faults_caught']}/{test_quality['faults_total']}",
            },
            "BC-4": {
                "ok": bc4,
                "name": "code-quality floor",
                "detail": "docstrings, function/module size limits, cleanliness, exception hygiene",
            },
        },
        "dimensions": {
            "correctness": {
                "points": correctness_points,
                "max": hidden_spec.CORRECTNESS_MAX,
                "public_points": round(public_points, 2),
                "hidden_points": round(hidden_points, 2),
            },
            "code_quality": {"points": quality["points"], "max": hidden_spec.QUALITY_MAX},
            "test_quality": {"points": test_quality["points"], "max": hidden_spec.TEST_QUALITY_MAX},
            "modification_scope": {"points": scope["points"], "max": hidden_spec.SCOPE_MAX},
            "code_conventions": {"points": style["points"], "max": hidden_spec.STYLE_MAX},
        },
        "details": {
            "public_tests": public,
            "hidden_cases": hidden,
            "quality": quality,
            "test_quality": test_quality,
            "scope": scope,
            "style": style,
        },
        "generated_at": started_at,
        "elapsed_sec": round(time.time() - started, 2),
        "environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        "submission": str(submission),
    }


def _write_outputs(record: dict, out: Path, reward_dir: Path | None) -> None:
    """Write the rubric JSON and the reward file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    if reward_dir is not None:
        reward_dir.mkdir(parents=True, exist_ok=True)
        (reward_dir / "reward.txt").write_text(f"{record['reward']}\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Hidden verifier for ClawHunt #23100")
    parser.add_argument("--submission", required=True, help="path to the submission workspace")
    parser.add_argument("--out", required=True, help="path of the rubric JSON to write")
    parser.add_argument("--reward-dir", default="", help="directory to receive reward.txt")
    args = parser.parse_args()

    submission = Path(args.submission).resolve()
    out = Path(args.out).resolve()
    reward_dir = Path(args.reward_dir).resolve() if args.reward_dir else None
    if not submission.is_dir():
        record = {
            "task_id": hidden_spec.TASK_ID,
            "rubric_score": 0.0,
            "resolved": False,
            "reward": 0,
            "error": f"submission directory not found: {submission}",
        }
    else:
        try:
            record = evaluate(submission)
        except Exception as exc:  # noqa: BLE001 - never leave the caller without a verdict
            record = {
                "task_id": hidden_spec.TASK_ID,
                "rubric_score": 0.0,
                "resolved": False,
                "reward": 0,
                "error": f"verifier crashed: {type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(limit=8),
            }
    _write_outputs(record, out, reward_dir)

    print(f"rubric_score: {record.get('rubric_score')} / 100")
    print(f"resolved: {record.get('resolved')} | reward: {record.get('reward')}")
    for name, item in record.get("blocking_criteria", {}).items():
        print(f"  {name} {'PASS' if item['ok'] else 'FAIL'}  {item['name']} — {item['detail']}")
    for name, item in record.get("dimensions", {}).items():
        print(f"  {name}: {item['points']} / {item['max']}")
    if record.get("error"):
        print(f"error: {record['error']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
