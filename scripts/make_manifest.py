"""Rebuild the verifier manifest and the reference package copy.

Usage (from the repository root)::

    python scripts/make_manifest.py

* copies ``harbor/solution/kestrel`` to
  ``harbor/tests/verifier/reference_kestrel`` (the reference the verifier uses
  to judge the submission's regression tests);
* records SHA-256 hashes of the starter workspace (``baseline_files``) and of
  the protected files (``protected_files``) in
  ``harbor/tests/verifier/manifest.json``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "harbor" / "environment" / "workspace"
SOLUTION = ROOT / "harbor" / "solution" / "kestrel"
VERIFIER = ROOT / "harbor" / "tests" / "verifier"
REFERENCE = VERIFIER / "reference_kestrel"

PROTECTED = [
    "docs/SPEC.md",
    "tests/test_public.py",
    "README.md",
    "pyproject.toml",
    ".gitignore",
]
IGNORED = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv", "venv"}


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_workspace_files() -> list[Path]:
    """Return all non-cache files of the starter workspace."""
    files: list[Path] = []
    for path in sorted(WORKSPACE.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(WORKSPACE)
        if any(part in IGNORED for part in rel.parts):
            continue
        if path.suffix in (".pyc", ".pyo"):
            continue
        files.append(path)
    return files


def main() -> None:
    """Rebuild the reference copy and the manifest."""
    if REFERENCE.exists():
        shutil.rmtree(REFERENCE)
    shutil.copytree(SOLUTION, REFERENCE, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    baseline = {
        path.relative_to(WORKSPACE).as_posix(): sha256_file(path) for path in iter_workspace_files()
    }
    missing = [rel for rel in PROTECTED if rel not in baseline]
    if missing:
        raise SystemExit(f"protected file(s) missing from the starter workspace: {missing}")
    manifest = {
        "task_id": "clawhunt-23100",
        "spec": "docs/SPEC.md",
        "protected_files": {rel: baseline[rel] for rel in PROTECTED},
        "baseline_files": baseline,
        "allowed_edit_prefixes": ["kestrel/"],
        "allowed_new_files": ["tests/test_generators.py"],
        "test_file": "tests/test_generators.py",
        "reference_package": "reference_kestrel",
        "public_tests": 38,
        "hidden_cases": 55,
    }
    (VERIFIER / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(f"reference package: {len(list(REFERENCE.glob('*.py')))} modules -> {REFERENCE}")
    print(f"baseline files: {len(baseline)} | protected: {len(PROTECTED)}")


if __name__ == "__main__":
    main()
