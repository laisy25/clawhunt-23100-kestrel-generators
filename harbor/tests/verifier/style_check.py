"""Code-convention checks for the Kestrel submission (10 points).

Checks over ``kestrel/**/*.py``: line width, whitespace/newline hygiene, module
docstrings, naming and import placement.  Conventions are not a blocking
criterion, but they contribute 10 of the 100 rubric points.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

MAX_LINE_LENGTH = 100

_SNAKE = re.compile(r"^_?[a-z][a-z0-9_]*$")
_CONSTANT = re.compile(r"^_?[A-Z][A-Z0-9_]*$")
_CLASS = re.compile(r"^_?[A-Z][A-Za-z0-9]*$")
_DUNDER = re.compile(r"^__[A-Za-z0-9_]+__$")


def _iter_python_files(submission: Path) -> list[Path]:
    """Return all ``kestrel/**/*.py`` files, sorted."""
    root = submission / "kestrel"
    if not root.is_dir():
        return []
    files = [path for path in root.rglob("*.py") if "__pycache__" not in path.parts]
    return sorted(files)


def _valid_identifier(name: str, pattern: re.Pattern[str]) -> bool:
    """True when ``name`` is a dunder or matches ``pattern``."""
    return bool(_DUNDER.match(name) or pattern.match(name))


def _top_level_imports_before_code(tree: ast.Module) -> tuple[bool, list[str]]:
    """Check that module-level imports precede all other statements."""
    issues: list[str] = []
    seen_code = False
    for index, stmt in enumerate(tree.body):
        is_docstring = (
            index == 0
            and isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        )
        if is_docstring:
            continue
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            if seen_code:
                issues.append(f"line {stmt.lineno}: import after non-import statement")
            for alias in stmt.names:
                if alias.name == "*":
                    issues.append(f"line {stmt.lineno}: wildcard import")
        else:
            seen_code = True
    return not issues, issues


def run_style_check(submission: Path) -> dict:
    """Evaluate the code-convention dimension for one submission workspace."""
    files = _iter_python_files(submission)
    width_issues: list[str] = []
    whitespace_issues: list[str] = []
    docstring_issues: list[str] = []
    naming_issues: list[str] = []
    import_issues: list[str] = []
    syntax_issues: list[str] = []

    for path in files:
        rel = path.relative_to(submission).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            syntax_issues.append(f"{rel}: cannot read ({type(exc).__name__})")
            continue
        if "\r" in text:
            whitespace_issues.append(f"{rel}: file uses CR/CRLF line endings")
        if not text.endswith("\n"):
            whitespace_issues.append(f"{rel}: file does not end with a newline")
        for number, line in enumerate(text.splitlines(), start=1):
            if "\t" in line:
                whitespace_issues.append(f"{rel}:{number}: tab character")
            if line != line.rstrip():
                whitespace_issues.append(f"{rel}:{number}: trailing whitespace")
            if len(line) > MAX_LINE_LENGTH:
                width_issues.append(f"{rel}:{number}: line is {len(line)} chars (limit 100)")
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError as exc:
            syntax_issues.append(f"{rel}: syntax error: {exc.msg} (line {exc.lineno})")
            continue

        if not (ast.get_docstring(tree) or "").strip():
            docstring_issues.append(f"{rel}: missing module docstring")

        imports_ok, issues = _top_level_imports_before_code(tree)
        import_issues.extend(f"{rel}: {issue}" for issue in issues)

        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not _valid_identifier(stmt.name, _SNAKE):
                    naming_issues.append(f"{rel}:{stmt.lineno}: function {stmt.name!r} is not snake_case")
                for arg in [
                    *stmt.args.posonlyargs,
                    *stmt.args.args,
                    *stmt.args.kwonlyargs,
                ]:
                    if arg.arg in ("self", "cls"):
                        continue
                    if not _valid_identifier(arg.arg, _SNAKE):
                        naming_issues.append(f"{rel}:{stmt.lineno}: argument {arg.arg!r} is not snake_case")
                if stmt.args.vararg is not None and not _valid_identifier(stmt.args.vararg.arg, _SNAKE):
                    naming_issues.append(f"{rel}:{stmt.lineno}: *{stmt.args.vararg.arg} is not snake_case")
                if stmt.args.kwarg is not None and not _valid_identifier(stmt.args.kwarg.arg, _SNAKE):
                    naming_issues.append(f"{rel}:{stmt.lineno}: **{stmt.args.kwarg.arg} is not snake_case")
            elif isinstance(stmt, ast.ClassDef):
                if not _valid_identifier(stmt.name, _CLASS):
                    naming_issues.append(f"{rel}:{stmt.lineno}: class {stmt.name!r} is not PascalCase")
                for item in stmt.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if not _valid_identifier(item.name, _SNAKE):
                            naming_issues.append(
                                f"{rel}:{item.lineno}: method {item.name!r} is not snake_case"
                            )
                        for arg in [
                            *item.args.posonlyargs,
                            *item.args.args,
                            *item.args.kwonlyargs,
                        ]:
                            if arg.arg in ("self", "cls"):
                                continue
                            if not _valid_identifier(arg.arg, _SNAKE):
                                naming_issues.append(
                                    f"{rel}:{item.lineno}: argument {arg.arg!r} is not snake_case"
                                )
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        allowed = (
                            _valid_identifier(target.id, _SNAKE)
                            or _valid_identifier(target.id, _CONSTANT)
                            or _valid_identifier(target.id, _CLASS)
                        )
                        if not allowed:
                            naming_issues.append(
                                f"{rel}:{stmt.lineno}: module name {target.id!r} is not snake_case/upper"
                            )

    line_width_ok = not width_issues and not syntax_issues
    whitespace_ok = not whitespace_issues
    docstrings_ok = not docstring_issues and not syntax_issues
    naming_ok = not naming_issues
    imports_ok = not import_issues and not syntax_issues

    breakdown = {
        "line_width": 2.0 if line_width_ok else 0.0,
        "whitespace_newline": 2.0 if whitespace_ok else 0.0,
        "module_docstrings": 2.0 if docstrings_ok else 0.0,
        "naming": 2.0 if naming_ok else 0.0,
        "import_placement": 2.0 if imports_ok else 0.0,
    }
    points = sum(breakdown.values())
    return {
        "ok": points >= 10.0 and not syntax_issues,
        "points": points,
        "max": 10.0,
        "breakdown": breakdown,
        "files": [path.relative_to(submission).as_posix() for path in files],
        "syntax_issues": syntax_issues[:10],
        "line_width_issues": width_issues[:15],
        "whitespace_issues": whitespace_issues[:15],
        "docstring_issues": docstring_issues[:10],
        "naming_issues": naming_issues[:15],
        "import_issues": import_issues[:15],
        "limits": {"max_line_length": MAX_LINE_LENGTH},
    }


__all__ = ["MAX_LINE_LENGTH", "run_style_check"]
