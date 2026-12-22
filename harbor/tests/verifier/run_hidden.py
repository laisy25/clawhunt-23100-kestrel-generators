"""Run the hidden generator cases against one submission workspace.

The parent verifier launches this script in a fresh Python process with the
submission workspace on ``sys.path``.  It imports the submission's ``kestrel``
package, runs every case from ``hidden_cases.py`` and writes a JSON report to
``--out``.  Running in a child process keeps a misbehaving submission from
taking the verifier down and gives the parent a hard timeout it can enforce.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import traceback
from pathlib import Path

VERIFIER_DIR = Path(__file__).resolve().parent


def _run_all(kestrel: object) -> list[dict[str, object]]:
    import hidden_cases

    results: list[dict[str, object]] = []
    for name, group, case in hidden_cases.CASES:
        try:
            case(kestrel)
        except BaseException as exc:  # noqa: BLE001 - report every failure mode
            detail = f"{type(exc).__name__}: {exc}"
            if not str(exc):
                detail = type(exc).__name__
            results.append({"name": name, "group": group, "ok": False, "error": detail})
        else:
            results.append({"name": name, "group": group, "ok": True, "error": ""})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run hidden Kestrel generator cases")
    parser.add_argument("--submission", required=True, help="path to the workspace root")
    parser.add_argument("--out", required=True, help="path of the JSON report to write")
    args = parser.parse_args()

    submission = Path(args.submission).resolve()
    sys.path.insert(0, str(VERIFIER_DIR))
    sys.path.insert(0, str(submission))

    try:
        import hidden_cases  # noqa: F811 - imported here to report import errors cleanly
    except BaseException as exc:  # noqa: BLE001 - verifier bug guard
        report = {
            "import_error": f"cannot import hidden cases: {type(exc).__name__}: {exc}",
            "results": [],
            "cases": 0,
            "passed": 0,
        }
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        return 1

    try:
        kestrel = importlib.import_module("kestrel")
    except BaseException as exc:  # noqa: BLE001 - submission import failure is a result
        report = {
            "import_error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=6),
            "results": [
                {"name": name, "group": group, "ok": False, "error": "kestrel import failed"}
                for name, group, _ in hidden_cases.CASES
            ],
            "cases": len(hidden_cases.CASES),
            "passed": 0,
        }
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0

    results = _run_all(kestrel)
    report = {
        "import_error": "",
        "results": results,
        "cases": len(results),
        "passed": sum(1 for item in results if item["ok"]),
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"hidden cases: {report['passed']}/{report['cases']} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
