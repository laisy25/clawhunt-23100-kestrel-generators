"""Rebuild all local evidence for the Kestrel task package.

Usage (from the repository root)::

    python scripts/run_local_check.py

The script builds clean throw-away workspaces from the starter + reference
solution, runs the public/hidden test suites, runs the hidden verifier on the
reference, the unmodified baseline and five calibration variants (scope
violation, stray file, weak tests, missing docstring, injected defect), checks
that the reference regression tests catch all three injected defects, and
writes everything under ``evidence/``.  It writes nothing outside the system
temp directory and ``evidence/``.

Not run here: ``docker build`` and ``harbor run`` (Docker is not installed on
this machine); the same ``run_verifier.py`` entry point is used locally.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "harbor" / "environment" / "workspace"
SOLUTION = ROOT / "harbor" / "solution"
VERIFIER = ROOT / "harbor" / "tests" / "verifier"
EVIDENCE = ROOT / "evidence"
WEAK_TESTS = ROOT / "scripts" / "fixtures" / "weak_test_generators.py"

sys.path.insert(0, str(VERIFIER))
import faults as faults_mod  # noqa: E402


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


def run(command: list[str], cwd: Path, timeout: int = 600) -> tuple[int, str]:
    """Run a command capturing combined output."""
    completed = subprocess.run(
        command,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=_env(),
        **_hidden_flags(),
    )
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def clean_copy(source: Path, target: Path) -> None:
    """Copy a directory, skipping caches and bytecode."""
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns(
            "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "*.pyc", "*.pyo", ".git"
        ),
    )


def build_reference(target: Path) -> Path:
    """Build a workspace = starter + reference package + reference tests."""
    clean_copy(WORKSPACE, target)
    for path in sorted((SOLUTION / "kestrel").glob("*.py")):
        shutil.copy2(path, target / "kestrel" / path.name)
    shutil.copy2(SOLUTION / "tests" / "test_generators.py", target / "tests" / "test_generators.py")
    return target


def apply_fault(workspace: Path, fault: dict) -> None:
    """Apply one fault's literal patches to a reference workspace."""
    for rel, old, new in fault["patches"]:
        path = workspace / "kestrel" / rel
        text = path.read_text(encoding="utf-8")
        if old not in text:
            raise RuntimeError(f"patch did not match {rel}: {old[:60]!r}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF newlines."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("\r\n", "\n"), encoding="utf-8")


def run_verifier(submission: Path, name: str, workdir: Path) -> dict:
    """Run the hidden verifier on a workspace and save JSON + text evidence."""
    out = workdir / f"rubric-{name}.json"
    reward_dir = workdir / f"reward-{name}"
    rc, output = run(
        [
            sys.executable,
            str(VERIFIER / "run_verifier.py"),
            "--submission",
            str(submission),
            "--out",
            str(out),
            "--reward-dir",
            str(reward_dir),
        ],
        cwd=ROOT,
    )
    if not out.is_file():
        raise RuntimeError(f"verifier produced no rubric for {name}: rc={rc}\n{output[-800:]}")
    record = json.loads(out.read_text(encoding="utf-8"))
    write_text(EVIDENCE / f"verifier_{name}.json", json.dumps(record, ensure_ascii=False, indent=1))
    lines = [
        f"# ClawHunt #23100 hidden verifier - {name}",
        f"# generated: {datetime.now().isoformat(timespec='seconds')}",
        f"# submission: {submission}",
        f"# command: python harbor/tests/verifier/run_verifier.py --submission <ws> --out <rubric.json> --reward-dir <dir>",
        "",
        output.strip(),
        "",
        f"reward.txt: {record.get('reward')}",
    ]
    write_text(EVIDENCE / f"verifier_{name}.txt", "\n".join(lines) + "\n")
    return record


def main() -> int:
    """Run the full local check and rebuild evidence/."""
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="kestrel-localcheck-") as tmp:
        base = Path(tmp)
        reference = build_reference(base / "reference")

        # 1) reference suite: 38 public + 24 generator regression tests + ruff
        rc, output = run(
            [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-p", "no:asyncio"],
            reference,
        )
        rc_ruff, ruff_out = run(["ruff", "check", "kestrel", "tests"], reference)
        hidden_json = base / "hidden.json"
        rc_hidden, hidden_out = run(
            [
                sys.executable,
                str(VERIFIER / "run_hidden.py"),
                "--submission",
                str(reference),
                "--out",
                str(hidden_json),
            ],
            reference,
        )
        tests_txt = [
            "# ClawHunt #23100 - reference solution tests and hidden cases",
            f"# generated: {datetime.now().isoformat(timespec='seconds')}",
            "# workspace: starter + harbor/solution/kestrel/*.py + harbor/solution/tests/test_generators.py",
            "",
            "$ python -m pytest tests -q",
            output.strip(),
            "",
            "$ ruff check kestrel tests",
            ruff_out.strip(),
            "",
            "$ python harbor/tests/verifier/run_hidden.py --submission <reference workspace> --out hidden.json",
            hidden_out.strip(),
            "",
        ]
        if rc != 0 or rc_ruff != 0 or rc_hidden != 0:
            tests_txt.append(f"ERROR: rc pytest={rc} ruff={rc_ruff} hidden={rc_hidden}")
        write_text(EVIDENCE / "tests.txt", "\n".join(tests_txt) + "\n")
        print(f"[tests] pytest rc={rc}; ruff rc={rc_ruff}; hidden rc={rc_hidden}")

        # 2) verifier on the reference, the baseline and the calibration variants
        results["reference"] = run_verifier(reference, "reference", base)

        baseline = base / "baseline"
        clean_copy(WORKSPACE, baseline)
        results["baseline"] = run_verifier(baseline, "baseline", base)

        scope_variant = build_reference(base / "variant_scope_violation")
        pyproject = scope_variant / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8").replace(
                'testpaths = ["tests"]\n', 'testpaths = ["tests"]\naddopts = "-q"\n'
            ),
            encoding="utf-8",
        )
        results["scope_violation"] = run_verifier(scope_variant, "scope_violation", base)

        overreach = build_reference(base / "variant_overreach_file")
        write_text(overreach / "notes.md", "scratch notes from the solving session\n")
        results["overreach_file"] = run_verifier(overreach, "overreach_file", base)

        weak = build_reference(base / "variant_weak_tests")
        shutil.copy2(WEAK_TESTS, weak / "tests" / "test_generators.py")
        results["weak_tests"] = run_verifier(weak, "weak_tests", base)

        missing_doc = build_reference(base / "variant_missing_docstring")
        assembler = missing_doc / "kestrel" / "assembler.py"
        text = assembler.read_text(encoding="utf-8")
        stripped = re.sub(
            r'(def assemble\(source: str\) -> Program:\n)    """.*?"""\n',
            r"\1",
            text,
            count=1,
            flags=re.S,
        )
        if stripped == text:
            raise RuntimeError("could not remove the assemble() docstring for the variant")
        assembler.write_text(stripped, encoding="utf-8")
        results["missing_docstring"] = run_verifier(missing_doc, "missing_docstring", base)

        faulty = build_reference(base / "variant_fault_close")
        apply_fault(faulty, faults_mod.FAULTS[2])
        results["fault_close_skips_cleanup"] = run_verifier(faulty, "fault_close_skips_cleanup", base)

        # 3) reference tests vs the three injected defects
        mutant_lines = [
            "# ClawHunt #23100 - reference regression tests vs injected defects",
            "# test file: harbor/solution/tests/test_generators.py (24 tests, 88 asserts)",
            "# each variant = reference implementation + exactly one semantic defect",
            "",
        ]
        for fault in faults_mod.FAULTS:
            ws = build_reference(base / f"mutant-{fault['name']}")
            apply_fault(ws, fault)
            rc_m, out_m = run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "tests/test_generators.py",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "-p",
                    "no:asyncio",
                ],
                ws,
            )
            failed = re.search(r"(\d+) failed", out_m)
            caught = rc_m != 0
            tail = " | ".join(line.strip() for line in out_m.strip().splitlines()[-2:])
            mutant_lines.append(
                f"{fault['name']}: {'CAUGHT' if caught else 'MISSED'} "
                f"(rc={rc_m}, failed={failed.group(1) if failed else 0})"
            )
            mutant_lines.append(f"  defect: {fault['description']}")
            mutant_lines.append(f"  pytest: {tail}")
            mutant_lines.append("")
        write_text(EVIDENCE / "mutants.txt", "\n".join(mutant_lines) + "\n")
        print("[mutants] written evidence/mutants.txt")

    write_text(
        EVIDENCE / "summary.json",
        json.dumps(
            {
                name: {
                    "score": record["rubric_score"],
                    "resolved": record["resolved"],
                    "reward": record["reward"],
                    "blocking": {key: item["ok"] for key, item in record["blocking_criteria"].items()},
                    "dimensions": record["dimensions"],
                }
                for name, record in results.items()
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
    )
    print("\n=== summary ===")
    for name, record in results.items():
        blocking = " ".join(
            f"{key}={'PASS' if item['ok'] else 'FAIL'}"
            for key, item in record["blocking_criteria"].items()
        )
        print(f"{name:28s} {record['rubric_score']:6.2f}  reward={record['reward']}  {blocking}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
