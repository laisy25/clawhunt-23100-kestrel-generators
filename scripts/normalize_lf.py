"""Normalise every text file in the delivery to LF line endings.

Usage (from the repository root)::

    python scripts/normalize_lf.py            # rewrite CRLF/CR text files as LF
    python scripts/normalize_lf.py --check    # report files that are not LF-only

The platform counts proposal/README characters on the raw string and git stores
text files with LF (``.gitattributes``), so the delivery keeps every text file
LF-only.  Run this before ``make_sha256sums.py`` after regenerating evidence on
Windows.  Binary files (containing NUL bytes) and ignored directories are
skipped.
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv", "venv"}
IGNORED_SUFFIXES = (".pyc", ".pyo")


def iter_text_files() -> list[Path]:
    """Return text files of the delivery (binary files are skipped)."""
    files: list[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in IGNORED_DIRS for part in rel.parts) or path.suffix in IGNORED_SUFFIXES:
            continue
        data = path.read_bytes()
        if b"\x00" in data:
            continue
        files.append(path)
    return files


def main() -> int:
    """Report or fix CR/CRLF line endings."""
    parser = argparse.ArgumentParser(description="Normalise delivery text files to LF")
    parser.add_argument("--check", action="store_true", help="only report non-LF files")
    args = parser.parse_args()
    bad: list[Path] = []
    fixed = 0
    for path in iter_text_files():
        data = path.read_bytes()
        if b"\r" not in data:
            continue
        bad.append(path)
        if not args.check:
            path.write_bytes(data.replace(b"\r\n", b"\n").replace(b"\r", b"\n"))
            fixed += 1
    if args.check:
        for path in bad:
            print(f"CR/CRLF: {path.relative_to(ROOT).as_posix()}")
        print(f"non-LF text files: {len(bad)}")
        return 1 if bad else 0
    print(f"normalised text files: {fixed} (already LF: {len(iter_text_files()) - fixed})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
