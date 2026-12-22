"""Mechanical code-quality checks for the Kestrel submission.

The checks are listed in ``docs/SPEC.md`` section 8.3 and scored by
``RUBRIC.md``.  They operate on the AST and raw text of ``kestrel/**/*.py``;
the submission is never imported here.

Blocking floor (BC-4): docstrings, function/module size limits and cleanliness
(no debug artifacts, no bare or silently-swallowing exception handlers).
Annotations, nesting depth and module-level mutable state contribute points but
are not part of the blocking floor.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

MAX_FUNCTION_LINES = 90
MAX_MODULE_LINES = 900
MAX_NESTING = 4

_DEBUG_MARKERS = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
_NESTING_TYPES: tuple[type, ...] = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.With,
    ast.AsyncWith,
)
if hasattr(ast, "Match"):
    _NESTING_TYPES = _NESTING_TYPES + (ast.Match,)
_MUTABLE_FACTORIES = frozenset({"list", "dict", "set", "bytearray", "defaultdict", "deque", "Counter"})
_MUTABLE_LITERALS = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)


def _iter_python_files(submission: Path) -> list[Path]:
    """Return all ``kestrel/**/*.py`` files, sorted."""
    root = submission / "kestrel"
    if not root.is_dir():
        return []
    files = [path for path in root.rglob("*.py") if "__pycache__" not in path.parts]
    return sorted(files)


def _is_public(name: str) -> bool:
    """True for names that are part of the module's public surface."""
    return not name.startswith("_")


def _has_docstring(node: ast.AST) -> bool:
    """True when ``node`` carries a non-empty docstring."""
    doc = ast.get_docstring(node)  # type: ignore[arg-type]
    return bool(doc and doc.strip())


def _annotated_args(args: ast.arguments) -> bool:
    """True when every non-self parameter carries an annotation."""
    every = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    for arg in every:
        if arg.arg in ("self", "cls"):
            continue
        if arg.annotation is None:
            return False
    if args.vararg is not None and args.vararg.annotation is None:
        return False
    if args.kwarg is not None and args.kwarg.annotation is None:
        return False
    return True


def _is_annotated(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """True when a public function/method is fully annotated."""
    return func.returns is not None and _annotated_args(func.args)


def _max_nesting(func: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Maximum depth of nested control-flow blocks inside ``func``.

    ``elif`` branches continue the same conditional chain and therefore do not
    add a nesting level; nested ``def``/``lambda`` bodies are checked on their
    own and do not count towards the enclosing function.
    """
    best = 0

    def walk(node: ast.AST, depth: int) -> None:
        nonlocal best
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and node is not func:
            return
        if isinstance(node, ast.If):
            current = depth + 1
            if current > best:
                best = current
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.If) and any(child is item for item in node.orelse):
                    walk(child, depth)
                else:
                    walk(child, current)
            return
        if isinstance(node, _NESTING_TYPES):
            depth += 1
            if depth > best:
                best = depth
        for child in ast.iter_child_nodes(node):
            walk(child, depth)

    walk(func, 0)
    return best


def _is_mutable_value(node: ast.AST) -> bool:
    """True when an expression creates a mutable container at import time."""
    if isinstance(node, _MUTABLE_LITERALS):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in _MUTABLE_FACTORIES
    return False


def _module_mutable_offenders(tree: ast.Module, rel: str) -> list[str]:
    """Return descriptions of module-level mutable state and ``global`` use."""
    offenders: list[str] = []
    for stmt in tree.body:
        targets: list[ast.expr] = []
        value: ast.AST | None = None
        if isinstance(stmt, ast.Assign):
            targets = list(stmt.targets)
            value = stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            targets = [stmt.target]
            value = stmt.value
        if value is not None and _is_mutable_value(value):
            for target in targets:
                if isinstance(target, ast.Name) and target.id != "__all__":
                    offenders.append(f"{rel}:{stmt.lineno}: module-level mutable {target.id}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            offenders.append(f"{rel}:{node.lineno}: global statement")
    return offenders


def run_quality_check(submission: Path) -> dict:
    """Evaluate the code-quality dimension for one submission workspace."""
    files = _iter_python_files(submission)
    missing_module_docs: list[str] = []
    missing_public_docs: list[str] = []
    missing_method_docs: list[str] = []
    missing_annotations: list[str] = []
    overlong_functions: list[dict] = []
    overlong_modules: list[dict] = []
    deep_nesting: list[dict] = []
    debug_issues: list[str] = []
    exception_issues: list[str] = []
    mutable_issues: list[str] = []
    syntax_errors: list[str] = []

    for path in files:
        rel = path.relative_to(submission).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=rel)
        except (OSError, UnicodeDecodeError) as exc:
            syntax_errors.append(f"{rel}: cannot read ({type(exc).__name__})")
            continue
        except SyntaxError as exc:
            syntax_errors.append(f"{rel}: syntax error: {exc.msg} (line {exc.lineno})")
            continue

        line_count = len(text.splitlines())
        if line_count > MAX_MODULE_LINES:
            overlong_modules.append({"file": rel, "lines": line_count})
        if not _has_docstring(tree):
            missing_module_docs.append(rel)

        for marker in _DEBUG_MARKERS.findall(text):
            debug_issues.append(f"{rel}: contains {marker} marker")

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "print":
                    debug_issues.append(f"{rel}:{node.lineno}: print() call")
                if node.func.id == "breakpoint":
                    debug_issues.append(f"{rel}:{node.lineno}: breakpoint() call")
            if isinstance(node, ast.ExceptHandler):
                if node.type is None:
                    exception_issues.append(f"{rel}:{node.lineno}: bare except")
                body = list(node.body)
                if body and all(
                    isinstance(stmt, ast.Pass)
                    or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
                    for stmt in body
                ):
                    exception_issues.append(f"{rel}:{node.lineno}: empty exception handler")

        mutable_issues.extend(_module_mutable_offenders(tree, rel))

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            name = node.name
            parent_is_public_class = False
            for parent in ast.walk(tree):
                if isinstance(parent, ast.ClassDef) and _is_public(parent.name):
                    if any(child is node for child in parent.body):
                        parent_is_public_class = True
                        break
            is_top_level = any(child is node for child in tree.body)
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            if length > MAX_FUNCTION_LINES:
                overlong_functions.append({"file": rel, "name": name, "lines": length})
            nesting = _max_nesting(node)
            if nesting > MAX_NESTING:
                deep_nesting.append({"file": rel, "name": name, "nesting": nesting})
            if is_top_level and _is_public(name):
                if not _has_docstring(node):
                    missing_public_docs.append(f"{rel}:{node.lineno}: {name}")
                if not _is_annotated(node):
                    missing_annotations.append(f"{rel}:{node.lineno}: {name}")
            elif parent_is_public_class and _is_public(name):
                if not _has_docstring(node):
                    missing_method_docs.append(f"{rel}:{node.lineno}: {name}")
                if not _is_annotated(node):
                    missing_annotations.append(f"{rel}:{node.lineno}: {name}")
            elif is_top_level and name.startswith("__") and name.endswith("__"):
                pass

        for node in tree.body:
            if isinstance(node, ast.ClassDef) and _is_public(node.name):
                if not _has_docstring(node):
                    missing_public_docs.append(f"{rel}:{node.lineno}: class {node.name}")

    module_docs_ok = not missing_module_docs and not syntax_errors
    symbol_docs_ok = not missing_public_docs
    method_docs_ok = not missing_method_docs
    docstrings_ok = module_docs_ok and symbol_docs_ok and method_docs_ok
    annotations_ok = not missing_annotations
    function_sizes_ok = not overlong_functions
    module_sizes_ok = not overlong_modules
    nesting_ok = not deep_nesting
    debug_ok = not debug_issues
    exception_ok = not exception_issues
    clean_ok = debug_ok and exception_ok
    globals_ok = not mutable_issues

    breakdown = {
        "module_docstrings": 1.0 if module_docs_ok else 0.0,
        "public_symbol_docstrings": 2.0 if symbol_docs_ok else 0.0,
        "public_method_docstrings": 1.0 if method_docs_ok else 0.0,
        "public_annotations": 2.0 if annotations_ok else 0.0,
        "function_sizes": 2.0 if function_sizes_ok else 0.0,
        "module_sizes": 2.0 if module_sizes_ok else 0.0,
        "nesting": 2.0 if nesting_ok else 0.0,
        "debug_cleanliness": 1.0 if debug_ok else 0.0,
        "exception_hygiene": 1.0 if exception_ok else 0.0,
        "module_globals": 1.0 if globals_ok else 0.0,
    }
    points = sum(breakdown.values())
    blocking_ok = (
        module_docs_ok
        and symbol_docs_ok
        and method_docs_ok
        and function_sizes_ok
        and module_sizes_ok
        and clean_ok
        and not syntax_errors
    )
    return {
        "ok": points >= 15.0,
        "blocking_ok": blocking_ok,
        "points": points,
        "max": 15.0,
        "breakdown": breakdown,
        "files": [path.relative_to(submission).as_posix() for path in files],
        "syntax_errors": syntax_errors[:10],
        "missing_module_docstrings": missing_module_docs[:10],
        "missing_public_docstrings": missing_public_docs[:15],
        "missing_method_docstrings": missing_method_docs[:15],
        "missing_annotations": missing_annotations[:15],
        "overlong_functions": overlong_functions[:15],
        "overlong_modules": overlong_modules[:10],
        "deep_nesting": deep_nesting[:15],
        "debug_issues": debug_issues[:15],
        "exception_issues": exception_issues[:15],
        "mutable_issues": mutable_issues[:15],
        "limits": {
            "max_function_lines": MAX_FUNCTION_LINES,
            "max_module_lines": MAX_MODULE_LINES,
            "max_nesting": MAX_NESTING,
        },
    }


__all__ = ["MAX_FUNCTION_LINES", "MAX_MODULE_LINES", "MAX_NESTING", "run_quality_check"]
