"""Weak regression-test fixture used to calibrate the verifier.

It meets the size floor (5 test functions, >= 12 asserts), passes against the
reference implementation and fails against the starter, but it only exercises
basic yielding/return/throwing: it never sends a value into a suspended
generator, never uses ``yield from``, and never closes a suspended generator.
Consequently it catches none of the three injected defects, so BC-3 must fail.
"""

from __future__ import annotations

import pytest

from kestrel import VelaException, VM, assemble


def _run(source: str, name: str, args: tuple = ()):
    return VM(assemble(source)).call(name, list(args))


def _stop(action):
    with pytest.raises(StopIteration) as info:
        action()
    return info.value.value


SEQ = """
.func gen 0 1
    CONST 1
    YIELD
    POP
    CONST 2
    YIELD
    POP
    CONST 3
    RETURN
"""


def test_lazy_body_and_sequence() -> None:
    marks: list = []
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'start'
        APPEND
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN
    """
    g = _run(source, "gen", (marks,))
    assert marks == []
    assert next(g) == 1
    assert marks == ["start"]
    assert _stop(lambda: next(g)) == 2


def test_iteration_and_list() -> None:
    g = _run(SEQ, "gen")
    assert iter(g) is g
    assert list(g) == [1, 2]
    g2 = _run(SEQ, "gen")
    assert [value for value in g2] == [1, 2]


def test_return_value_and_repeated_next() -> None:
    g = _run(SEQ, "gen")
    assert next(g) == 1
    assert next(g) == 2
    assert _stop(lambda: next(g)) == 3
    assert _stop(lambda: next(g)) is None


def test_fresh_send_non_none_type_error() -> None:
    g = _run(SEQ, "gen")
    with pytest.raises(TypeError):
        g.send(5)
    assert next(g) == 1


def test_throw_uncaught_propagates() -> None:
    g = _run(SEQ, "gen")
    assert next(g) == 1
    exc = VelaException("boom")
    with pytest.raises(VelaException) as info:
        g.throw(exc)
    assert info.value is exc
    assert _stop(lambda: next(g)) is None
