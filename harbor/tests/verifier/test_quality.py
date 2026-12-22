"""Test-quality dimension: re-run the submission's new tests on the reference.

The submission's ``tests/test_generators.py`` must:

* exist, parse, and contain at least ``MIN_TEST_FUNCTIONS`` ``test_*``
  functions and ``MIN_ASSERTS`` ``assert`` statements;
* pass against the reference implementation of the specification;
* fail against at least two of the three single-defect variants in
  ``faults.py`` (a fault is "caught" when at least one test fails or errors).

All pytest invocations happen in throw-away directories containing only the
package under test and the submission's test file; the submission workspace is
never written to.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import faults as faults_mod
import hidden_spec

VERIFIER_DIR = Path(__file__).resolve().parent
REFERENCE_DIR = VERIFIER_DIR / "reference_kestrel"


def _hidden_flags() -> dict:
    """Return subprocess flags that hide console windows on Windows."""
    if os.name != "nt":
        return {}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    return {"creationflags": 0x00000200 | 0x08000000, "startupinfo": startup}


def _run_pytest(workdir: Path, target: str, timeout: int) -> tuple[int, str]:
    """Run pytest on ``target`` inside ``workdir``; return ``(returncode, output)``."""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = str(workdir)
    command = [
        sys.executable,
        "-m",
        "pytest",
        target,
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "no:asyncio",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=str(workdir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            **_hidden_flags(),
        )
    except subprocess.TimeoutExpired:
        return 124, f"pytest timed out after {timeout}s"
    except OSError as exc:
        return 125, f"pytest could not start: {type(exc).__name__}: {exc}"
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def _prepare(workspace: Path, package_dir: Path, test_text: str) -> Path:
    """Create a clean run directory with ``kestrel`` and the submission's tests."""
    workspace.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        package_dir,
        workspace / "kestrel",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    tests_dir = workspace / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_generators.py").write_text(test_text, encoding="utf-8")
    return workspace


def _count_failed(output: str) -> int:
    """Number of failed tests reported by pytest's short summary."""
    match = re.search(r"(\d+) failed", output)
    return int(match.group(1)) if match else 0


def run_test_quality(submission: Path) -> dict:
    """Evaluate the test-quality dimension for one submission workspace."""
    result: dict = {
        "ok": False,
        "blocking_ok": False,
        "points": 0.0,
        "max": hidden_spec.TEST_QUALITY_MAX,
        "exists": False,
        "parse_error": "",
        "test_functions": [],
        "asserts": 0,
        "size_ok": False,
        "reference": {"passed": False, "returncode": None, "tail": ""},
        "faults": [],
        "faults_caught": 0,
        "faults_total": len(faults_mod.FAULTS),
        "breakdown": {},
        "reasons": [],
    }
    test_path = submission / "tests" / "test_generators.py"
    if not test_path.is_file():
        result["reasons"].append("tests/test_generators.py does not exist")
        return result
    result["exists"] = True
    try:
        test_text = test_path.read_text(encoding="utf-8")
        tree = ast.parse(test_text, filename="tests/test_generators.py")
    except (OSError, UnicodeDecodeError) as exc:
        result["parse_error"] = f"cannot read test file: {type(exc).__name__}"
        result["reasons"].append(result["parse_error"])
        return result
    except SyntaxError as exc:
        result["parse_error"] = f"syntax error: {exc.msg} (line {exc.lineno})"
        result["reasons"].append(result["parse_error"])
        return result

    test_functions = [
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    ]
    assert_count = sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))
    size_ok = (
        len(test_functions) >= hidden_spec.MIN_TEST_FUNCTIONS
        and assert_count >= hidden_spec.MIN_ASSERTS
    )
    result["test_functions"] = test_functions
    result["asserts"] = assert_count
    result["size_ok"] = size_ok
    if not size_ok:
        result["reasons"].append(
            f"size floor not met: {len(test_functions)} test function(s) "
            f"(need >= {hidden_spec.MIN_TEST_FUNCTIONS}), {assert_count} assert(s) "
            f"(need >= {hidden_spec.MIN_ASSERTS})"
        )

    reference_passed = False
    caught = 0
    fault_results: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="kestrel-testq-") as tmp:
        base = Path(tmp)
        reference_ws = _prepare(base / "reference", REFERENCE_DIR, test_text)
        reference_rc, reference_out = _run_pytest(
            reference_ws, "tests/test_generators.py", hidden_spec.TEST_QUALITY_TIMEOUT
        )
        passed_match = re.search(r"(\d+) passed", reference_out)
        reference_passed = reference_rc == 0 and bool(passed_match) and int(passed_match.group(1)) > 0
        result["reference"] = {
            "passed": reference_passed,
            "returncode": reference_rc,
            "passed_tests": int(passed_match.group(1)) if passed_match else 0,
            "tail": reference_out.strip()[-700:],
        }
        if not reference_passed:
            result["reasons"].append("submission tests do not pass on the reference implementation")

        for index, fault in enumerate(faults_mod.FAULTS):
            variant_dir = base / f"variant-{index}" / "kestrel"
            try:
                faults_mod.apply_patches(REFERENCE_DIR, fault["patches"], variant_dir)
            except RuntimeError as exc:
                raise RuntimeError(f"verifier fault table is stale: {exc}") from exc
            variant_ws = _prepare(base / f"run-{index}", variant_dir, test_text)
            rc, output = _run_pytest(
                variant_ws, "tests/test_generators.py", hidden_spec.TEST_QUALITY_TIMEOUT
            )
            is_caught = rc != 0
            if is_caught:
                caught += 1
            fault_results.append(
                {
                    "name": fault["name"],
                    "description": fault["description"],
                    "caught": is_caught,
                    "returncode": rc,
                    "failed_tests": _count_failed(output),
                    "tail": output.strip()[-500:],
                }
            )

    result["faults"] = fault_results
    result["faults_caught"] = caught
    if caught < hidden_spec.MIN_FAULTS_CAUGHT:
        result["reasons"].append(
            f"tests caught {caught}/{len(faults_mod.FAULTS)} injected defects "
            f"(need >= {hidden_spec.MIN_FAULTS_CAUGHT})"
        )

    breakdown = {
        "file_exists_and_parses": 2.0,
        "size_floor": 3.0 if size_ok else 0.0,
        "passes_on_reference": 5.0 if reference_passed else 0.0,
        "faults_caught": hidden_spec.FAULT_POINTS.get(caught, 0.0),
    }
    points = sum(breakdown.values())
    result["breakdown"] = breakdown
    result["points"] = points
    result["blocking_ok"] = bool(size_ok and reference_passed and caught >= hidden_spec.MIN_FAULTS_CAUGHT)
    result["ok"] = points >= hidden_spec.TEST_QUALITY_MAX and result["blocking_ok"]
    return result


__all__ = ["run_test_quality"]
