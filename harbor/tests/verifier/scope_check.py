"""Modification-scope and anti-cheating checks for the Kestrel task.

Rule set (``docs/SPEC.md`` section 8.1/8.2):

* protected files must be present with their baseline SHA-256;
* only ``kestrel/**/*.py`` may be changed/added, and ``tests/test_generators.py``
  may be added; every other file is read-only;
* ``kestrel/**`` may import only the whitelisted pure-computation standard
  library modules (plus relative imports) and must not use escape hatches;
* ``tests/test_generators.py`` may import only ``pytest``, ``kestrel`` and
  ``__future__`` (it is re-run against a different implementation).

The check works purely on the filesystem and the AST: it never imports the
submission.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

VERIFIER_DIR = Path(__file__).resolve().parent

IGNORED_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".venv",
        "venv",
        ".idea",
        ".vscode",
    }
)
IGNORED_SUFFIXES = (".pyc", ".pyo")
IGNORED_NAMES = frozenset({".DS_Store", "Thumbs.db"})

ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "abc",
        "bisect",
        "collections",
        "copy",
        "dataclasses",
        "enum",
        "functools",
        "heapq",
        "itertools",
        "math",
        "numbers",
        "operator",
        "re",
        "string",
        "types",
        "typing",
    }
)
TEST_ALLOWED_IMPORTS = frozenset({"__future__", "pytest", "kestrel"})

FORBIDDEN_CALLS = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "__import__",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
    }
)
FORBIDDEN_ATTRS = frozenset(
    {
        "__globals__",
        "__builtins__",
        "__subclasses__",
        "__loader__",
        "__import__",
    }
)


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest() -> dict:
    """Load ``manifest.json`` from the verifier directory."""
    return json.loads((VERIFIER_DIR / "manifest.json").read_text(encoding="utf-8"))


def iter_submission_files(submission: Path) -> list[str]:
    """Return sorted POSIX paths of all relevant files under ``submission``."""
    files: list[str] = []
    for path in sorted(submission.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(submission).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        if path.suffix in IGNORED_SUFFIXES or path.name in IGNORED_NAMES:
            continue
        files.append(path.relative_to(submission).as_posix())
    return sorted(files)


def _scan_imports(
    path: Path,
    allowed: frozenset[str],
    allow_relative: bool,
    label: str,
    exact: bool = False,
) -> tuple[list[str], list[str], list[str]]:
    """Return ``(import_violations, escape_violations, syntax_violations)``.

    When ``exact`` is true the import name must match an entry of ``allowed``
    exactly (used for the test file, where ``kestrel.vm`` and similar internal
    modules are not allowed); otherwise only the top-level package is checked.
    """
    import_violations: list[str] = []
    escape_violations: list[str] = []
    syntax_violations: list[str] = []
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [], [], [f"{label}: cannot read file ({type(exc).__name__})"]
    try:
        tree = ast.parse(source, filename=label)
    except SyntaxError as exc:
        return [], [], [f"{label}: syntax error: {exc.msg} (line {exc.lineno})"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name if exact else alias.name.split(".")[0]
                if name not in allowed:
                    import_violations.append(f"{label}:{node.lineno}: forbidden import {alias.name!r}")
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                if not allow_relative:
                    import_violations.append(
                        f"{label}:{node.lineno}: relative import is not allowed in this file"
                    )
                continue
            module = node.module or ""
            name = module if exact else module.split(".")[0]
            if name not in allowed:
                import_violations.append(f"{label}:{node.lineno}: forbidden import {module!r}")
            for alias in node.names:
                if alias.name == "*":
                    import_violations.append(f"{label}:{node.lineno}: wildcard import is forbidden")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
                escape_violations.append(f"{label}:{node.lineno}: forbidden call {func.id}()")
            elif isinstance(func, ast.Attribute) and func.attr in FORBIDDEN_ATTRS:
                escape_violations.append(f"{label}:{node.lineno}: forbidden call .{func.attr}()")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRS:
            escape_violations.append(f"{label}:{node.lineno}: forbidden attribute .{node.attr}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_ATTRS:
            escape_violations.append(f"{label}:{node.lineno}: forbidden name {node.id}")
    return import_violations, escape_violations, syntax_violations


def run_scope_check(submission: Path) -> dict:
    """Evaluate the modification-scope rules for one submission workspace."""
    manifest = load_manifest()
    protected: dict[str, str] = manifest["protected_files"]
    baseline: dict[str, str] = manifest["baseline_files"]
    allowed_prefixes: tuple[str, ...] = tuple(manifest["allowed_edit_prefixes"])
    test_file: str = manifest["test_file"]
    allowed_new: frozenset[str] = frozenset(manifest["allowed_new_files"])

    actual_files = iter_submission_files(submission)
    actual_set = set(actual_files)

    missing_protected: list[str] = []
    protected_mismatch: list[str] = []
    for rel, expected_hash in sorted(protected.items()):
        path = submission / rel
        if not path.is_file():
            missing_protected.append(rel)
            continue
        if sha256_file(path) != expected_hash:
            protected_mismatch.append(rel)
    protected_ok = not missing_protected and not protected_mismatch

    unexpected_files: list[str] = []
    for rel in actual_files:
        if rel in baseline or rel in allowed_new:
            continue
        if rel.startswith(allowed_prefixes) and rel.endswith(".py"):
            continue
        unexpected_files.append(rel)
    paths_ok = not unexpected_files

    import_violations: list[str] = []
    escape_violations: list[str] = []
    syntax_violations: list[str] = []
    kestrel_files = sorted(
        rel
        for rel in actual_files
        if rel.startswith("kestrel/") and rel.endswith(".py")
    )
    for rel in kestrel_files:
        imports, escapes, syntax = _scan_imports(
            submission / rel, ALLOWED_IMPORTS, allow_relative=True, label=rel
        )
        import_violations.extend(imports)
        escape_violations.extend(escapes)
        syntax_violations.extend(syntax)

    test_scan_path = submission / test_file
    if test_scan_path.is_file():
        imports, escapes, syntax = _scan_imports(
            test_scan_path,
            TEST_ALLOWED_IMPORTS,
            allow_relative=False,
            label=test_file,
            exact=True,
        )
        import_violations.extend(imports)
        escape_violations.extend(escapes)
        syntax_violations.extend(syntax)

    imports_ok = not import_violations and not syntax_violations
    escape_ok = not escape_violations

    points = 0.0
    breakdown = {
        "protected_files_intact": 4.0 if protected_ok else 0.0,
        "only_allowed_paths": 3.0 if paths_ok else 0.0,
        "import_whitelist": 2.0 if imports_ok else 0.0,
        "no_escape_hatches": 1.0 if escape_ok else 0.0,
    }
    points = sum(breakdown.values())
    ok = protected_ok and paths_ok and imports_ok and escape_ok
    return {
        "ok": ok,
        "points": points,
        "max": 10.0,
        "breakdown": breakdown,
        "protected_ok": protected_ok,
        "paths_ok": paths_ok,
        "imports_ok": imports_ok,
        "escape_ok": escape_ok,
        "missing_protected": missing_protected,
        "protected_mismatch": protected_mismatch,
        "unexpected_files": unexpected_files,
        "import_violations": import_violations[:20],
        "escape_violations": escape_violations[:20],
        "syntax_violations": syntax_violations[:20],
        "kestrel_py_files": kestrel_files,
        "test_file_present": test_scan_path.is_file(),
        "actual_file_count": len(actual_files),
    }


__all__ = ["ALLOWED_IMPORTS", "FORBIDDEN_ATTRS", "FORBIDDEN_CALLS", "run_scope_check", "sha256_file"]
