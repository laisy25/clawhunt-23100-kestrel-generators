"""Generate SHA256SUMS (all delivered files) and evidence/MANIFEST.sha256.

Usage (from the repository root)::

    python scripts/make_sha256sums.py

* ``SHA256SUMS``          - every delivered file except itself, caches, VCS
                            data and ``evidence/MANIFEST.sha256``;
* ``evidence/MANIFEST.sha256`` - every file under ``evidence/`` except the
                            manifest itself.

Run this after the last content change (and after evidence rebuilds).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv", "venv"}
IGNORED_SUFFIXES = (".pyc", ".pyo")
IGNORED_NAMES = {".DS_Store", "Thumbs.db"}


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_files(root: Path) -> list[Path]:
    """Return all non-cache files below ``root``."""
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        if path.suffix in IGNORED_SUFFIXES or path.name in IGNORED_NAMES:
            continue
        files.append(path)
    return files


def main() -> None:
    """Write SHA256SUMS and evidence/MANIFEST.sha256."""
    lines: list[str] = []
    count = 0
    for path in iter_files(ROOT):
        rel = path.relative_to(ROOT).as_posix()
        if rel in ("SHA256SUMS", "evidence/MANIFEST.sha256"):
            continue
        lines.append(f"{sha256_file(path)}  {rel}")
        count += 1
    (ROOT / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"SHA256SUMS: {count} files")

    evidence_lines: list[str] = []
    evidence_count = 0
    for path in iter_files(EVIDENCE):
        rel = path.relative_to(EVIDENCE).as_posix()
        if rel == "MANIFEST.sha256":
            continue
        evidence_lines.append(f"{sha256_file(path)}  {rel}")
        evidence_count += 1
    (EVIDENCE / "MANIFEST.sha256").write_text("\n".join(evidence_lines) + "\n", encoding="utf-8")
    print(f"evidence/MANIFEST.sha256: {evidence_count} files")


if __name__ == "__main__":
    main()
