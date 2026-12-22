"""Single-defect variants of the reference generator runtime.

The submission's ``tests/test_generators.py`` is re-run against the reference
implementation and against each of these three variants.  A variant is the
reference package with exactly one semantic defect applied by literal text
replacement; the verifier asserts that every replacement matched, so a stale
patch fails loudly instead of silently producing a no-op mutant.

Defect classes:

* ``fault_send_value_dropped`` — a value sent into a suspended generator is
  dropped (the ``YIELD`` expression evaluates to ``None``);
* ``fault_delegate_return_value_dropped`` — the value of a ``yield from``
  expression is always ``None`` instead of the delegate's return value;
* ``fault_close_skips_cleanup`` — ``close()`` marks the generator closed
  without injecting ``GeneratorExit``, so cleanup handlers never run.
"""

from __future__ import annotations

from pathlib import Path

PACKAGE_DIR_NAME = "kestrel"

FAULTS: list[dict] = [
    {
        "name": "fault_send_value_dropped",
        "description": "send(v) resumes the generator but the suspended YIELD evaluates to None.",
        "patches": [
            (
                "generator.py",
                '                if mode == "send":\n'
                "                    frame.stack.append(value)\n",
                '                if mode == "send":\n'
                "                    frame.stack.append(None)\n",
            )
        ],
    },
    {
        "name": "fault_delegate_return_value_dropped",
        "description": "yield from always evaluates to None instead of the delegate's return value.",
        "patches": [
            (
                "generator.py",
                "                frame.stack.append(stop.value)\n",
                "                frame.stack.append(None)\n",
            ),
            (
                "generator.py",
                "                        frame.stack.append(payload)\n",
                "                        frame.stack.append(None)\n",
            ),
        ],
    },
    {
        "name": "fault_close_skips_cleanup",
        "description": "close() marks the generator closed without running its cleanup handlers.",
        "patches": [
            (
                "generator.py",
                '        try:\n'
                '            self._resume("close", GeneratorExit())\n'
                "        except GeneratorExit:\n"
                "            return None\n"
                "        except StopIteration:\n"
                "            return None\n"
                '        self._state = "closed"\n'
                '        raise GeneratorProtocolError("generator ignored GeneratorExit")\n',
                '        self._state = "closed"\n'
                "        return None\n",
            )
        ],
    },
]


def apply_patches(reference_dir: Path, patches: list[tuple[str, str, str]], target_dir: Path) -> None:
    """Copy ``reference_dir`` to ``target_dir`` and apply the literal patches.

    Raises:
        RuntimeError: if a patch's search text is not found in its file, which
            means the reference implementation and the fault table diverged.
    """
    import shutil

    shutil.copytree(reference_dir, target_dir, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for rel, old, new in patches:
        path = target_dir / rel
        text = path.read_text(encoding="utf-8")
        if old not in text:
            raise RuntimeError(f"fault patch did not match {rel}: {old[:60]!r}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")


__all__ = ["FAULTS", "PACKAGE_DIR_NAME", "apply_patches"]
