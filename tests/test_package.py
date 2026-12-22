"""Package-level acceptance tests for the ClawHunt #23100 delivery.

These tests verify the delivery itself (not the task's own acceptance): the
four required parts, the Harbor layout, the rubric/blocking crosswalk, the
hidden-case inventory, the starter manifest, the model-trial artifacts, the
licensing/originality records, the evidence verdicts and the checksum list.

Run with::

    python -m pytest -q
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "harbor" / "environment" / "workspace"
SOLUTION = ROOT / "harbor" / "solution"
VERIFIER = ROOT / "harbor" / "tests" / "verifier"
EVIDENCE = ROOT / "evidence"

sys.path.insert(0, str(VERIFIER))

import faults  # noqa: E402
import hidden_cases  # noqa: E402
import hidden_spec  # noqa: E402
import quality_check  # noqa: E402
import scope_check  # noqa: E402
import style_check  # noqa: E402
import test_quality  # noqa: E402


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read(path: Path) -> str:
    """Read a UTF-8 text file from the delivery."""
    return path.read_text(encoding="utf-8")


def test_four_parts_present() -> None:
    """Task, environment, reference solution, rubric + blocking criteria exist."""
    required = [
        "TASK.md",
        "RUBRIC.md",
        "BLOCKING_CRITERIA.md",
        "SOURCES_AND_LICENSES.md",
        "README.md",
        "MODEL_TRIAL.md",
        "LICENSE",
        "LICENSE-DOCS.md",
        "harbor/instruction.md",
        "harbor/task.toml",
        "harbor/environment/Dockerfile",
        "harbor/environment/workspace/README.md",
        "harbor/environment/workspace/docs/SPEC.md",
        "harbor/environment/workspace/pyproject.toml",
        "harbor/environment/workspace/.gitignore",
        "harbor/environment/workspace/tests/test_public.py",
        "harbor/solution/solve.sh",
        "harbor/solution/tests/test_generators.py",
        "harbor/tests/test.sh",
        "harbor/tests/verifier/run_verifier.py",
        "harbor/tests/verifier/run_hidden.py",
        "harbor/tests/verifier/hidden_cases.py",
        "harbor/tests/verifier/quality_check.py",
        "harbor/tests/verifier/style_check.py",
        "harbor/tests/verifier/scope_check.py",
        "harbor/tests/verifier/test_quality.py",
        "harbor/tests/verifier/faults.py",
        "harbor/tests/verifier/hidden_spec.py",
        "harbor/tests/verifier/manifest.json",
        "scripts/run_local_check.py",
        "scripts/score_trial.py",
        "scripts/make_manifest.py",
        "scripts/make_sha256sums.py",
        "identify.py",
    ]
    missing = [rel for rel in required if not (ROOT / rel).is_file()]
    assert not missing, f"missing deliverable(s): {missing}"

    # starter modules + reference modules
    starter_modules = sorted(path.name for path in (WORKSPACE / "kestrel").glob("*.py"))
    reference_modules = sorted(path.name for path in (SOLUTION / "kestrel").glob("*.py"))
    assert starter_modules == ["__init__.py", "assembler.py", "bytecode.py", "errors.py", "vm.py"]
    assert "generator.py" in reference_modules
    assert set(starter_modules) <= set(reference_modules)
    assert not list((WORKSPACE / "kestrel").glob("generator.py"))
    # task statement copies are identical
    assert read(ROOT / "TASK.md") == read(ROOT / "harbor" / "instruction.md")


def test_harbor_task_definition() -> None:
    """Harbor 1.4 package metadata and container layout are consistent."""
    task = tomllib.loads(read(ROOT / "harbor" / "task.toml"))
    assert task["schema_version"] == "1.4"
    assert task["task"]["name"] == "laisy25/kestrel-generators"
    metadata = task["metadata"]
    assert metadata["difficulty"] == "expert"
    assert metadata["category"] == "feature-implementation"
    assert metadata["task_id"] == "clawhunt-23100"
    assert metadata["domain"] == "virtual-machine-runtime"
    assert "RUBRIC.md" in metadata["rubric"] and "BLOCKING_CRITERIA.md" in metadata["blocking_criteria"]
    environment = task["environment"]
    assert environment["workdir"] == "/app"
    assert environment["network_mode"] == "no-network"
    assert task["verifier"]["timeout_sec"] >= 300

    dockerfile = read(ROOT / "harbor" / "environment" / "Dockerfile")
    assert "FROM python:3.12-slim" in dockerfile
    assert "pytest==9.2.0" in dockerfile and "ruff==0.17.6" in dockerfile
    assert "COPY workspace/ /app/" in dockerfile

    test_sh = read(ROOT / "harbor" / "tests" / "test.sh")
    assert "run_verifier.py" in test_sh and "--reward-dir" in test_sh
    assert "reward.txt" in test_sh and "writing reward 0" in test_sh

    solve_sh = read(ROOT / "harbor" / "solution" / "solve.sh")
    assert "test_generators.py" in solve_sh
    assert "kestrel" in solve_sh and "pytest" in solve_sh


def test_rubric_and_blocking() -> None:
    """Rubric dimensions/criteria are documented and backed by executable checks."""
    rubric = read(ROOT / "RUBRIC.md")
    blocking = read(ROOT / "BLOCKING_CRITERIA.md")
    for token in (
        "Correctness — 50 points",
        "Code quality — 15 points",
        "Test quality — 15 points",
        "Modification scope — 10 points",
        "Code conventions — 10 points",
        "BC-1",
        "BC-2",
        "BC-3",
        "BC-4",
    ):
        assert token in rubric, f"RUBRIC.md missing {token!r}"
    for token in ("BC-1", "BC-2", "BC-3", "BC-4", "reward   = 1 when resolved"):
        assert token in blocking, f"BLOCKING_CRITERIA.md missing {token!r}"
    for token in ("fault_send_value_dropped", "fault_delegate_return_value_dropped", "fault_close_skips_cleanup"):
        assert token in rubric and token in blocking

    # weights sum to 100 and the threshold is pinned
    assert hidden_spec.CORRECTNESS_MAX == 50.0
    assert hidden_spec.QUALITY_MAX == 15.0
    assert hidden_spec.TEST_QUALITY_MAX == 15.0
    assert hidden_spec.SCOPE_MAX == 10.0
    assert hidden_spec.STYLE_MAX == 10.0
    assert (
        hidden_spec.CORRECTNESS_MAX
        + hidden_spec.QUALITY_MAX
        + hidden_spec.TEST_QUALITY_MAX
        + hidden_spec.SCOPE_MAX
        + hidden_spec.STYLE_MAX
        == 100.0
    )
    assert hidden_spec.PASS_SCORE == 85.0
    assert hidden_spec.PUBLIC_WEIGHT + hidden_spec.HIDDEN_WEIGHT == hidden_spec.CORRECTNESS_MAX
    assert 2 <= hidden_spec.MIN_FAULTS_CAUGHT <= 3

    # the executable check modules expose the documented entry points
    assert callable(quality_check.run_quality_check)
    assert callable(style_check.run_style_check)
    assert callable(scope_check.run_scope_check)
    assert callable(test_quality.run_test_quality)
    assert (VERIFIER / "run_verifier.py").is_file()
    assert (VERIFIER / "run_hidden.py").is_file()

    # every hidden case group is documented in the rubric
    groups = sorted({group for _, group, _ in hidden_cases.CASES})
    assert groups == ["close", "delegation", "errors", "exceptions", "nested", "protocol", "send", "state"]
    for group in groups:
        assert f"`{group}`" in rubric, f"RUBRIC.md does not describe hidden group {group!r}"


def test_hidden_inventory() -> None:
    """Hidden cases match the manifest/spec counts and have unique names."""
    names = [name for name, _, _ in hidden_cases.CASES]
    assert len(names) == len(set(names))
    assert len(names) == hidden_spec.HIDDEN_CASES_EXPECTED == 55
    manifest = json.loads(read(VERIFIER / "manifest.json"))
    assert manifest["hidden_cases"] == len(names)
    assert manifest["public_tests"] == hidden_spec.PUBLIC_TESTS_EXPECTED == 38
    groups = [group for _, group, _ in hidden_cases.CASES]
    assert groups.count("protocol") == 10
    assert groups.count("send") == 3
    assert groups.count("exceptions") == 11
    assert groups.count("close") == 9
    assert groups.count("delegation") == 14
    assert groups.count("nested") == 2
    assert groups.count("state") == 2
    assert groups.count("errors") == 4
    public_text = read(WORKSPACE / "tests" / "test_public.py")
    public_functions = re.findall(r"^def (test_[a-z0-9_]+)\(", public_text, flags=re.M)
    assert len(public_functions) == 38
    assert len(set(public_functions)) == 38
    reference_tests = read(SOLUTION / "tests" / "test_generators.py")
    assert len(re.findall(r"^def (test_[a-z0-9_]+)\(", reference_tests, flags=re.M)) == 24
    assert len(re.findall(r"\bassert\b", reference_tests)) >= 80


def test_manifests() -> None:
    """Starter baseline hashes, protected hashes and the reference copy are pinned."""
    manifest = json.loads(read(VERIFIER / "manifest.json"))
    baseline = manifest["baseline_files"]
    actual = scope_check.iter_submission_files(WORKSPACE)
    assert sorted(baseline) == actual
    for rel, digest in baseline.items():
        assert sha256_file(WORKSPACE / rel) == digest, f"baseline hash drift: {rel}"
    for rel, digest in manifest["protected_files"].items():
        assert rel in baseline and baseline[rel] == digest
        assert sha256_file(WORKSPACE / rel) == digest
    # the verifier's reference package is the reference solution
    reference_files = sorted(path.name for path in (VERIFIER / "reference_kestrel").glob("*.py"))
    solution_files = sorted(path.name for path in (SOLUTION / "kestrel").glob("*.py"))
    assert reference_files == solution_files
    for name in solution_files:
        assert sha256_file(VERIFIER / "reference_kestrel" / name) == sha256_file(SOLUTION / "kestrel" / name)
    # scope check accepts the untouched starter and the reference workspace
    starter_scope = scope_check.run_scope_check(WORKSPACE)
    assert starter_scope["ok"], starter_scope["protected_mismatch"] + starter_scope["unexpected_files"]
    reference_scope = scope_check.run_scope_check(SOLUTION)
    # harbor/solution is not a full workspace (no docs/tests/public), so only
    # check that its kestrel modules pass the import/escape checks when overlaid.
    assert reference_scope["imports_ok"] and reference_scope["escape_ok"]


def test_fault_patches() -> None:
    """All three literal fault patches match the reference implementation."""
    assert len(faults.FAULTS) == 3
    names = [fault["name"] for fault in faults.FAULTS]
    assert names == [
        "fault_send_value_dropped",
        "fault_delegate_return_value_dropped",
        "fault_close_skips_cleanup",
    ]
    with tempfile.TemporaryDirectory(prefix="kestrel-package-") as tmp:
        for index, fault in enumerate(faults.FAULTS):
            target = Path(tmp) / f"variant-{index}"
            faults.apply_patches(VERIFIER / "reference_kestrel", fault["patches"], target)
            changed = [
                name
                for name in sorted(path.name for path in target.glob("*.py"))
                if sha256_file(target / name) != sha256_file(VERIFIER / "reference_kestrel" / name)
            ]
            assert changed == ["generator.py"], f"{fault['name']} changed {changed}"


def test_evidence_verdicts() -> None:
    """The evidence records the calibrated verdicts and 3/3 caught defects."""
    summary = json.loads(read(EVIDENCE / "summary.json"))
    expected = {
        "reference": (100.0, True, 1, "PASS", "PASS", "PASS", "PASS"),
        "baseline": (43.0, False, 0, "FAIL", "PASS", "FAIL", "PASS"),
        "scope_violation": (96.0, False, 0, "PASS", "FAIL", "PASS", "PASS"),
        "overreach_file": (97.0, False, 0, "PASS", "FAIL", "PASS", "PASS"),
        "weak_tests": (95.0, False, 0, "PASS", "PASS", "FAIL", "PASS"),
        "missing_docstring": (98.0, False, 0, "PASS", "PASS", "PASS", "FAIL"),
        "fault_close_skips_cleanup": (92.36, False, 0, "FAIL", "PASS", "PASS", "PASS"),
    }
    for name, (score, resolved, reward, bc1, bc2, bc3, bc4) in expected.items():
        assert name in summary, f"summary.json missing {name}"
        item = summary[name]
        assert item["score"] == score, (name, item["score"])
        assert item["resolved"] is resolved
        assert item["reward"] == reward
        assert item["blocking"] == {"BC-1": bc1 == "PASS", "BC-2": bc2 == "PASS", "BC-3": bc3 == "PASS", "BC-4": bc4 == "PASS"}

    reference = json.loads(read(EVIDENCE / "verifier_reference.json"))
    assert reference["rubric_score"] == 100.0 and reference["resolved"] is True
    assert reference["details"]["public_tests"]["passed"] == 38
    assert reference["details"]["hidden_cases"]["passed"] == 55
    assert reference["details"]["test_quality"]["faults_caught"] == 3
    assert reference["details"]["quality"]["points"] == 15.0

    baseline = json.loads(read(EVIDENCE / "verifier_baseline.json"))
    assert baseline["details"]["hidden_cases"]["passed"] == 0
    assert baseline["details"]["public_tests"]["passed"] == 38

    fault = json.loads(read(EVIDENCE / "verifier_fault_close_skips_cleanup.json"))
    assert fault["details"]["hidden_cases"]["passed"] == 45
    assert fault["blocking_criteria"]["BC-1"]["ok"] is False

    tests_txt = read(EVIDENCE / "tests.txt")
    assert "62 passed" in tests_txt
    assert "55/55 passed" in tests_txt
    assert "All checks passed!" in tests_txt
    mutants = read(EVIDENCE / "mutants.txt")
    assert mutants.count(": CAUGHT") == 3
    assert "MISSED" not in mutants


def test_model_trial_artifacts() -> None:
    """At least one mainstream-model trial with output and scoring is recorded."""
    trial_root = EVIDENCE / "model_trial"
    assert (trial_root / "prompt.md").is_file()
    prompt = read(trial_root / "prompt.md")
    assert "Kestrel" in prompt and "trial rules" in prompt.lower()
    runs = sorted(path for path in trial_root.glob("run-*") if path.is_dir())
    assert len(runs) >= 2, f"expected at least two trial runs, found {runs}"
    scored = []
    for run_dir in runs:
        result_path = run_dir / "verifier_result.json"
        assert result_path.is_file(), f"missing {result_path}"
        record = json.loads(read(result_path))
        assert record["task_id"] == "clawhunt-23100"
        assert record["rubric_score"] > 0
        assert record["resolved"] == (record["reward"] == 1)
        assert (run_dir / "submission").is_dir()
        assert (run_dir / "trial.diff").is_file()
        assert (run_dir / "changed_files.json").is_file()
        assert (run_dir / "verifier_summary.txt").is_file()
        scored.append((run_dir.name, record))
    run_a = [record for name, record in scored if "A" in name][0]
    assert run_a["details"]["hidden_cases"]["passed"] == 55
    assert run_a["details"]["public_tests"]["passed"] == 38
    assert run_a["blocking_criteria"]["BC-3"]["ok"] is False
    assert run_a["rubric_score"] == 85.0 and run_a["reward"] == 0
    assert run_a["details"]["test_quality"]["exists"] is False
    run_b = [record for name, record in scored if "B" in name][0]
    # run B is a complete attempt: it delivered a test file and passes BC-3
    assert run_b["details"]["test_quality"]["exists"] is True
    assert run_b["blocking_criteria"]["BC-3"]["ok"] is True
    assert run_b["details"]["public_tests"]["passed"] == 38
    assert run_b["details"]["hidden_cases"]["passed"] >= 1
    assert (run_b["details"]["hidden_cases"]["passed"] == 55) == run_b["blocking_criteria"]["BC-1"]["ok"]
    for run_dir in runs:
        assert (run_dir / "provenance.txt").is_file(), f"missing provenance in {run_dir}"

    model_trial = read(ROOT / "MODEL_TRIAL.md")
    assert "DeepSeek V4.1 Flash" in model_trial
    assert "run-A" in model_trial and "run-B" in model_trial
    assert "limitation" in model_trial.lower()


def test_sources_license() -> None:
    """Sources/licenses are documented, original, and dedup evidence is attached."""
    sources = read(ROOT / "SOURCES_AND_LICENSES.md")
    for token in ("Original", "MIT", "CC BY 4.0", "No real", "Docker is not installed", "pytest==9.2.0"):
        assert token in sources, f"SOURCES_AND_LICENSES.md missing {token!r}"
    license_text = read(ROOT / "LICENSE")
    assert "MIT License" in license_text and "Copyright (c) 2026 laisy25" in license_text
    docs_license = read(ROOT / "LICENSE-DOCS.md")
    assert "Creative Commons Attribution 4.0" in docs_license
    assert "training and evaluating AI models" in docs_license

    assert (EVIDENCE / "identify.txt").is_file()
    assert (EVIDENCE / "identify_check.txt").is_file()
    identify_txt = read(EVIDENCE / "identify.txt")
    assert "ClawHunt #23100" in identify_txt
    assert "content_fingerprint_sha256:" in identify_txt
    check_txt = read(EVIDENCE / "identify_check.txt")
    assert "no substantive overlap with sibling deliveries" in check_txt
    assert "RESULT: no substantive overlap" in check_txt
    assert "substantive: 0" in check_txt


def test_checksums() -> None:
    """SHA256SUMS and evidence/MANIFEST.sha256 match the delivered files."""
    sums_path = ROOT / "SHA256SUMS"
    assert sums_path.is_file()
    entries: dict[str, str] = {}
    for line in read(sums_path).splitlines():
        if not line.strip():
            continue
        digest, rel = line.split("  ", 1)
        entries[rel] = digest
    assert len(entries) >= 60, f"only {len(entries)} files in SHA256SUMS"
    for required in (
        "TASK.md",
        "RUBRIC.md",
        "BLOCKING_CRITERIA.md",
        "SOURCES_AND_LICENSES.md",
        "README.md",
        "MODEL_TRIAL.md",
        "harbor/instruction.md",
        "harbor/environment/workspace/kestrel/vm.py",
        "harbor/environment/workspace/docs/SPEC.md",
        "harbor/solution/kestrel/generator.py",
        "harbor/tests/verifier/reference_kestrel/generator.py",
        "harbor/tests/verifier/hidden_cases.py",
        "evidence/tests.txt",
        "evidence/summary.json",
        "evidence/model_trial/prompt.md",
    ):
        assert required in entries, f"SHA256SUMS does not cover {required}"
    for rel, digest in entries.items():
        path = ROOT / rel
        assert path.is_file(), f"SHA256SUMS lists a missing file: {rel}"
        assert sha256_file(path) == digest, f"SHA256SUMS mismatch: {rel}"
    manifest = EVIDENCE / "MANIFEST.sha256"
    assert manifest.is_file()
    manifest_entries = [
        line.split("  ", 1) for line in read(manifest).splitlines() if line.strip()
    ]
    assert len(manifest_entries) >= 20
    for digest, rel in manifest_entries:
        path = EVIDENCE / rel
        assert path.is_file(), f"evidence manifest lists a missing file: {rel}"
        assert sha256_file(path) == digest, f"evidence manifest mismatch: {rel}"


def test_workspace_hygiene() -> None:
    """Task workspaces and the verifier copy contain no caches or stray files."""
    forbidden_names = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".DS_Store"}
    for root in (WORKSPACE, SOLUTION, VERIFIER / "reference_kestrel"):
        for path in root.rglob("*"):
            assert path.name not in forbidden_names, f"cache/stray file in delivery: {path}"
            assert path.suffix not in (".pyc", ".pyo"), f"bytecode in delivery: {path}"
    # the starter has no generator module; the solution does
    assert not (WORKSPACE / "kestrel" / "generator.py").exists()
    assert (SOLUTION / "kestrel" / "generator.py").is_file()
    # README of the delivery and the task statement both mention the key terms
    readme = read(ROOT / "README.md")
    for token in ("Kestrel", "ClawHunt #23100", "100", "BC-1", "GitHub", "docker"):
        assert token.lower() in readme.lower(), f"README.md missing {token!r}"
    spec = read(WORKSPACE / "docs" / "SPEC.md")
    for token in ("YIELD_FROM", "GeneratorExit", "GeneratorProtocolError", "StopIteration", "RERAISE"):
        assert token in spec, f"SPEC.md missing {token!r}"
    # public README and SPEC reference the same command entry points
    assert "python -m pytest -q" in spec and "python -m pytest -q" in read(WORKSPACE / "README.md")
