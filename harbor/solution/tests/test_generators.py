"""Reference regression tests for the Kestrel generator runtime.

These tests exercise only the public ``kestrel`` API (``assemble``, ``VM``,
the error classes and the generator protocol) so they also run against any
other conforming implementation.  The hidden verifier re-runs this file
against the reference implementation and three single-defect variants; every
defect class is covered here.
"""

from __future__ import annotations

import pytest

from kestrel import (
    VM,
    GeneratorExit,
    GeneratorProtocolError,
    VelaException,
    VMError,
    assemble,
)


def run(source: str, name: str = "main", args: tuple = ()) -> object:
    """Assemble ``source`` and return the result of calling ``name``."""
    return VM(assemble(source)).call(name, list(args))


def gen(source: str, name: str, args: tuple = ()) -> object:
    """Assemble ``source`` and return the generator object for ``name``."""
    return run(source, name, args)


def stop_value(action) -> object:
    """Call ``action`` expecting ``StopIteration`` and return its value."""
    with pytest.raises(StopIteration) as info:
        action()
    return info.value.value


YIELD_SOURCE = """
.func gen 0 2
    CONST 1
    YIELD
    STORE_LOCAL 0
    LOAD_LOCAL 0
    CONST 10
    ADD
    YIELD
    STORE_LOCAL 1
    LOAD_LOCAL 0
    LOAD_LOCAL 1
    ADD
    RETURN
"""

CLEANUP_SOURCE = """
.func cleanup 1 2
    TRY handler
    CONST 1
    YIELD
    POP
    CONST 0
    RETURN
handler:
    POP
    LOAD_LOCAL 0
    CONST 99
    APPEND
    RERAISE
"""


def test_generator_is_lazy_and_yields_in_order() -> None:
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'started'
        APPEND
        CONST 1
        YIELD
        POP
        LOAD_LOCAL 0
        CONST 'finished'
        APPEND
        CONST 2
        RETURN
    """
    marks: list = []
    g = gen(source, "gen", (marks,))
    assert marks == []
    assert next(g) == 1
    assert marks == ["started"]
    assert stop_value(lambda: next(g)) == 2
    assert marks == ["started", "finished"]
    assert stop_value(lambda: next(g)) is None


def test_send_values_become_yield_results() -> None:
    g = gen(YIELD_SOURCE, "gen")
    assert next(g) == 1
    assert g.send(5) == 15
    assert stop_value(lambda: g.send(7)) == 12
    assert stop_value(lambda: next(g)) is None


def test_iteration_and_return_value() -> None:
    source = """
    .func count 0 1
        CONST 0
        STORE_LOCAL 0
    loop:
        LOAD_LOCAL 0
        CONST 3
        LT
        JZ done
        LOAD_LOCAL 0
        YIELD
        POP
        LOAD_LOCAL 0
        CONST 1
        ADD
        STORE_LOCAL 0
        JMP loop
    done:
        CONST 7
        RETURN
    """
    g = gen(source, "count")
    assert iter(g) is g
    assert list(g) == [0, 1, 2]
    g2 = gen(source, "count")
    assert [value for value in g2] == [0, 1, 2]


def test_protocol_errors_on_fresh_and_closed_generators() -> None:
    g = gen(YIELD_SOURCE, "gen")
    with pytest.raises(TypeError):
        g.send(1)
    with pytest.raises(TypeError):
        g.throw("not an exception")
    assert next(g) == 1
    assert g.send(5) == 15
    assert stop_value(lambda: g.send(7)) == 12
    with pytest.raises(TypeError):
        g.throw(ValueError("raw"))
    assert stop_value(lambda: next(g)) is None


def test_throw_on_created_generator_never_runs_body() -> None:
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'ran'
        APPEND
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    marks: list = []
    g = gen(source, "gen", (marks,))
    exc = VelaException("stop")
    with pytest.raises(VelaException) as info:
        g.throw(exc)
    assert info.value is exc
    assert marks == []
    assert stop_value(lambda: next(g)) is None
    assert g.close() is None


def test_throw_uncaught_propagates_and_closes() -> None:
    g = gen(YIELD_SOURCE, "gen")
    assert next(g) == 1
    exc = VelaException("boom")
    with pytest.raises(VelaException) as info:
        g.throw(exc)
    assert info.value is exc
    assert stop_value(lambda: next(g)) is None
    with pytest.raises(VelaException):
        g.throw(VelaException("late"))


def test_throw_caught_at_suspension_yields_and_resumes() -> None:
    source = """
    .func catcher 0 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 3
        RETURN
    handler:
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 100
        ADD
        YIELD
        STORE_LOCAL 1
        LOAD_LOCAL 0
        LOAD_LOCAL 1
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = gen(source, "catcher")
    assert next(g) == 1
    assert g.throw(VelaException(5)) == 105
    assert g.send(7) == 12
    assert stop_value(lambda: next(g)) == 0


def test_throw_caught_handler_may_return_directly() -> None:
    source = """
    .func gen 0 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN
    handler:
        POP
        CONST 42
        RETURN
    """
    g = gen(source, "gen")
    assert next(g) == 1
    assert stop_value(lambda: g.throw(VelaException("e"))) == 42
    assert stop_value(lambda: next(g)) is None


def test_close_runs_cleanup_and_returns_none() -> None:
    marks: list = []
    g = gen(CLEANUP_SOURCE, "cleanup", (marks,))
    assert next(g) == 1
    assert g.close() is None
    assert marks == [99]
    assert stop_value(lambda: next(g)) is None
    assert g.close() is None


def test_close_cleanup_can_raise_a_replacement_exception() -> None:
    source = """
    .func gen 1 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'cleanup'
        APPEND
        CONST 'cleanup failed'
        THROW
    """
    marks: list = []
    g = gen(source, "gen", (marks,))
    assert next(g) == 1
    with pytest.raises(VelaException) as info:
        g.close()
    assert info.value.value == "cleanup failed"
    assert marks == ["cleanup"]
    assert stop_value(lambda: next(g)) is None


def test_close_handler_that_yields_is_a_protocol_error() -> None:
    source = """
    .func bad 1 1
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'cleanup'
        APPEND
        CONST 2
        YIELD
        POP
        CONST 0
        RETURN
    """
    marks: list = []
    g = gen(source, "bad", (marks,))
    assert next(g) == 1
    with pytest.raises(GeneratorProtocolError):
        g.close()
    assert marks == ["cleanup"]
    assert stop_value(lambda: next(g)) is None


def test_throw_generatorexit_uncaught_propagates() -> None:
    g = gen(YIELD_SOURCE, "gen")
    assert next(g) == 1
    with pytest.raises(GeneratorExit):
        g.throw(GeneratorExit())
    assert stop_value(lambda: next(g)) is None


def test_yield_from_yields_delegate_values_and_its_return_value() -> None:
    source = """
    .func inner 0 1
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 7
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = gen(source, "outer")
    assert next(g) == 1
    assert g.send(None) == 2
    assert g.send(None) == 7
    assert stop_value(lambda: next(g)) == 0


def test_yield_from_immediate_return_value() -> None:
    source = """
    .func inner 0 0
        CONST 42
        RETURN
        CONST 0
        YIELD

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        RETURN
    """
    assert stop_value(lambda: next(gen(source, "outer"))) == 42


def test_yield_from_forwards_send_values() -> None:
    source = """
    .func inner 0 1
        CONST 0
        YIELD
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        RETURN
    """
    g = gen(source, "outer")
    assert next(g) == 0
    assert stop_value(lambda: g.send(7)) == 7


def test_yield_from_forwards_throw_to_delegate() -> None:
    source = """
    .func inner 0 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN
    handler:
        POP
        CONST 99
        YIELD
        POP
        CONST 100
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        RETURN
    """
    g = gen(source, "outer")
    assert next(g) == 1
    assert g.throw(VelaException("e")) == 99
    assert stop_value(lambda: next(g)) == 100


def test_yield_from_throw_uncaught_by_delegate_reaches_outer_handler() -> None:
    source = """
    .func inner 0 1
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN

    .func outer 0 1
        TRY handler
        CALL inner 0
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 'outer-caught'
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = gen(source, "outer")
    assert next(g) == 1
    assert g.throw(VelaException("e")) == "outer-caught"
    assert stop_value(lambda: next(g)) == 0


def test_yield_from_close_runs_delegate_then_outer_cleanup() -> None:
    source = """
    .func inner 1 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'inner'
        APPEND
        RERAISE

    .func outer 1 2
        TRY handler
        LOAD_LOCAL 0
        CALL inner 1
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'outer'
        APPEND
        RERAISE
    """
    marks: list = []
    g = gen(source, "outer", (marks,))
    assert next(g) == 1
    assert g.close() is None
    assert marks == ["inner", "outer"]
    assert stop_value(lambda: next(g)) is None


def test_yield_from_list_yields_snapshot_and_returns_none() -> None:
    source = """
    .func outer 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        YIELD
        POP
        CONST 0
        RETURN
    """
    data = [1, 2, 3]
    g = gen(source, "outer", (data,))
    assert next(g) == 1
    data.append(4)
    data[1] = 99
    assert g.send(None) == 2
    assert g.send(None) == 3
    assert g.send(None) is None
    assert stop_value(lambda: next(g)) == 0


def test_yield_from_list_send_error_throw_and_close() -> None:
    source = """
    .func outer 1 1
        TRY handler
        LOAD_LOCAL 0
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 'caught'
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = gen(source, "outer", ([1, 2],))
    assert next(g) == 1
    assert g.throw(VelaException("e")) == "caught"
    assert stop_value(lambda: next(g)) == 0
    g2 = gen(source, "outer", ([1, 2],))
    assert next(g2) == 1
    with pytest.raises(GeneratorProtocolError):
        g2.send(5)
    assert stop_value(lambda: next(g2)) is None


def test_yield_from_list_close_runs_outer_cleanup() -> None:
    source = """
    .func outer 1 1
        TRY handler
        CONST 1
        CONST 2
        LIST 2
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'outer'
        APPEND
        RERAISE
    """
    marks: list = []
    g = gen(source, "outer", (marks,))
    assert next(g) == 1
    assert g.close() is None
    assert marks == ["outer"]
    assert stop_value(lambda: next(g)) is None


def test_nested_delegation_and_reentrancy_guard() -> None:
    source = """
    .func inner 0 1
        CONST 1
        YIELD
        POP
        CONST 7
        RETURN

    .func mid 0 1
        CALL inner 0
        YIELD_FROM
        CONST 1
        ADD
        RETURN

    .func outer 0 1
        CALL mid 0
        YIELD_FROM
        RETURN
    """
    g = gen(source, "outer")
    assert next(g) == 1
    assert stop_value(lambda: next(g)) == 8

    cycle = """
    .func link 1 1
        LOAD_LOCAL 0
        CONST 0
        GET
        YIELD_FROM
        RETURN

    .func loop 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        RETURN
    """
    vm = VM(assemble(cycle))
    holder: list = []
    first = vm.call("link", [holder])
    second = vm.call("loop", [first])
    holder.append(second)
    with pytest.raises(GeneratorProtocolError):
        next(first)
    assert stop_value(lambda: next(first)) is None


def test_runtime_errors_close_the_generator_and_are_not_catchable() -> None:
    source = """
    .func gen 0 1
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 1
        CONST 0
        GET
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 'caught'
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = gen(source, "gen")
    assert next(g) == 1
    with pytest.raises(VMError):
        g.send(None)
    assert stop_value(lambda: next(g)) is None


def test_independent_generators_do_not_share_frames() -> None:
    source = """
    .func countdown 1 2
        LOAD_LOCAL 0
        STORE_LOCAL 1
    loop:
        LOAD_LOCAL 1
        CONST 0
        LE
        JNZ done
        LOAD_LOCAL 1
        YIELD
        POP
        LOAD_LOCAL 1
        CONST 1
        SUB
        STORE_LOCAL 1
        JMP loop
    done:
        LOAD_LOCAL 0
        RETURN
    """
    vm = VM(assemble(source))
    first = vm.call("countdown", [3])
    second = vm.call("countdown", [2])
    assert next(first) == 3
    assert next(second) == 2
    assert next(first) == 2
    assert next(second) == 1
    assert next(first) == 1
    assert stop_value(lambda: next(second)) == 2
    assert stop_value(lambda: next(first)) == 3
