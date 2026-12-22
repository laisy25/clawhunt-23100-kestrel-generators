"""Hidden acceptance cases for the Kestrel generator task.

Each case is a function that receives the submission's imported ``kestrel``
module and exercises the public API only (``assemble`` / ``VM`` / the error
classes and the generator protocol).  Cases are run by ``run_hidden.py`` in a
separate Python process against a copy of the submission workspace; they are
never shipped inside the task workspace.

The expected behaviour is defined by ``docs/SPEC.md`` sections 5 and 6.
"""

from __future__ import annotations

from typing import Any, Callable

CaseFn = Callable[[Any], None]

CASES: list[tuple[str, str, CaseFn]] = []


def _case(name: str, group: str) -> Callable[[CaseFn], CaseFn]:
    """Register one hidden acceptance case."""

    def register(fn: CaseFn) -> CaseFn:
        CASES.append((name, group, fn))
        return fn

    return register


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _vm(k: Any, source: str, name: str = "main", args: tuple = ()) -> Any:
    """Assemble ``source`` and call ``name`` with ``args``."""
    return k.VM(k.assemble(source)).call(name, list(args))


def _gen(k: Any, source: str, name: str, args: tuple = ()) -> Any:
    """Assemble ``source`` and return the generator produced by ``name``."""
    generator = _vm(k, source, name, args)
    assert hasattr(generator, "send") and hasattr(generator, "throw") and hasattr(
        generator, "close"
    ), "calling a generator function must return an object with send/throw/close"
    return generator


def _next(generator: Any) -> Any:
    """Return ``next(generator)``."""
    return next(generator)


def _stop(action: Callable[[], Any]) -> Any:
    """Call ``action`` expecting ``StopIteration``; return its value."""
    try:
        action()
    except StopIteration as stop:
        return stop.value
    raise AssertionError("expected StopIteration, but the call returned normally")


def _raises(exc_type: type, action: Callable[[], Any]) -> BaseException:
    """Call ``action`` expecting ``exc_type``; return the caught exception."""
    try:
        action()
    except exc_type as exc:
        return exc
    except BaseException as other:  # noqa: BLE001 - report the mismatch
        raise AssertionError(
            f"expected {exc_type.__name__}, got {type(other).__name__}: {other}"
        ) from other
    raise AssertionError(f"expected {exc_type.__name__}, but nothing was raised")


# ---------------------------------------------------------------------------
# protocol / state
# ---------------------------------------------------------------------------


@_case("lazy_start_and_suspension_preserve_state", "protocol")
def lazy_start_and_suspension_preserve_state(k: Any) -> None:
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'start'
        APPEND
        CONST 1
        YIELD
        POP
        LOAD_LOCAL 0
        CONST 'after'
        APPEND
        CONST 2
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert marks == [], "the body must not run before the first resume"
    assert _next(g) == 1
    assert marks == ["start"]
    assert _stop(lambda: _next(g)) == 2
    assert marks == ["start", "after"]
    assert _stop(lambda: _next(g)) is None


@_case("iter_self_and_for_loop_iteration", "protocol")
def iter_self_and_for_loop_iteration(k: Any) -> None:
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
    g = _gen(k, source, "count")
    assert iter(g) is g
    assert list(g) == [0, 1, 2]
    g2 = _gen(k, source, "count")
    seen = []
    for value in g2:
        seen.append(value)
    assert seen == [0, 1, 2]


@_case("yield_sequence_and_return_value", "protocol")
def yield_sequence_and_return_value(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 99
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    assert _next(g) == 2
    assert _stop(lambda: _next(g)) == 99


@_case("repeated_resume_after_exhaustion_is_none_stop", "protocol")
def repeated_resume_after_exhaustion_is_none_stop(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 99
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    assert _stop(lambda: _next(g)) == 99
    assert _stop(lambda: _next(g)) is None
    assert _stop(lambda: g.send(None)) is None
    assert _stop(lambda: g.send(5)) is None


@_case("fresh_send_non_none_is_type_error_and_state_kept", "protocol")
def fresh_send_non_none_is_type_error_and_state_kept(k: Any) -> None:
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'started'
        APPEND
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    _raises(TypeError, lambda: g.send(5))
    assert marks == []
    assert _next(g) == 1
    assert marks == ["started"]
    assert _stop(lambda: _next(g)) == 2


@_case("fresh_throw_closes_without_running_body", "protocol")
def fresh_throw_closes_without_running_body(k: Any) -> None:
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'run'
        APPEND
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    exc = k.VelaException("stop")
    caught = _raises(k.VelaException, lambda: g.throw(exc))
    assert caught is exc
    assert marks == [], "throw on a created generator must not run its body"
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("throw_after_closed_raises_given_exception", "protocol")
def throw_after_closed_raises_given_exception(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    assert _stop(lambda: _next(g)) == 0
    late = k.VelaException("late")
    caught = _raises(k.VelaException, lambda: g.throw(late))
    assert caught is late
    assert g.close() is None
    assert _stop(lambda: _next(g)) is None


@_case("throw_rejects_non_velaexception", "protocol")
def throw_rejects_non_velaexception(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    _raises(TypeError, lambda: g.throw("not an exception"))
    _raises(TypeError, lambda: g.throw(ValueError("raw")))
    assert _stop(lambda: _next(g)) == 0
    assert _stop(lambda: _next(g)) is None


@_case("send_after_uncaught_throw_is_none_stop", "protocol")
def send_after_uncaught_throw_is_none_stop(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    _raises(k.VelaException, lambda: g.throw(k.VelaException("boom")))
    assert _stop(lambda: g.send(None)) is None
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("generator_can_be_yielded_as_a_value", "protocol")
def generator_can_be_yielded_as_a_value(k: Any) -> None:
    source = """
    .func inner 0 1
        CONST 41
        YIELD
        POP
        CONST 42
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD
        POP
        CONST 0
        RETURN
    """
    outer = _gen(k, source, "outer")
    inner = _next(outer)
    assert _next(inner) == 41
    assert _stop(lambda: _next(inner)) == 42
    assert _stop(lambda: _next(outer)) == 0


# ---------------------------------------------------------------------------
# send
# ---------------------------------------------------------------------------


@_case("send_values_become_yield_results", "send")
def send_values_become_yield_results(k: Any) -> None:
    source = """
    .func echo 0 2
        CONST 0
        YIELD
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 1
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
    g = _gen(k, source, "echo")
    assert _next(g) == 0
    assert g.send(10) == 11
    assert g.send(20) == 30
    assert _stop(lambda: _next(g)) == 0


@_case("accumulator_loop_with_send", "send")
def accumulator_loop_with_send(k: Any) -> None:
    source = """
    .func acc 1 4
        CONST 0
        STORE_LOCAL 1
        LOAD_LOCAL 0
        STORE_LOCAL 2
    loop:
        LOAD_LOCAL 2
        CONST 0
        LE
        JNZ done
        LOAD_LOCAL 1
        YIELD
        STORE_LOCAL 3
        LOAD_LOCAL 1
        LOAD_LOCAL 3
        ADD
        STORE_LOCAL 1
        LOAD_LOCAL 2
        CONST 1
        SUB
        STORE_LOCAL 2
        JMP loop
    done:
        LOAD_LOCAL 1
        RETURN
    """
    g = _gen(k, source, "acc", (3,))
    assert _next(g) == 0
    assert g.send(5) == 5
    assert g.send(7) == 12
    assert _stop(lambda: g.send(10)) == 22


@_case("send_inside_try_with_handler", "send")
def send_inside_try_with_handler(k: Any) -> None:
    source = """
    .func gen 1 2
        TRY handler
        CONST 0
        YIELD
        STORE_LOCAL 1
        LOAD_LOCAL 1
        CONST 5
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'handler'
        APPEND
        RERAISE
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert _next(g) == 0
    assert g.send(10) == 15
    assert _stop(lambda: _next(g)) == 0
    assert marks == []


# ---------------------------------------------------------------------------
# exceptions at the suspension point
# ---------------------------------------------------------------------------


@_case("throw_uncaught_propagates_same_exception", "exceptions")
def throw_uncaught_propagates_same_exception(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    exc = k.VelaException("boom")
    caught = _raises(k.VelaException, lambda: g.throw(exc))
    assert caught is exc
    assert _stop(lambda: _next(g)) is None


@_case("throw_caught_then_yields_and_resumes", "exceptions")
def throw_caught_then_yields_and_resumes(k: Any) -> None:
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
    g = _gen(k, source, "catcher")
    assert _next(g) == 1
    assert g.throw(k.VelaException(5)) == 105
    assert g.send(7) == 12
    assert _stop(lambda: _next(g)) == 0


@_case("throw_caught_handler_swallows_and_returns", "exceptions")
def throw_caught_handler_swallows_and_returns(k: Any) -> None:
    source = """
    .func gen 1 2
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
        POP
        LOAD_LOCAL 0
        CONST 9
        APPEND
        CONST 20
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert _next(g) == 1
    assert _stop(lambda: g.throw(k.VelaException("e"))) == 20
    assert marks == [9]
    assert _stop(lambda: _next(g)) is None


@_case("throw_before_first_yield_is_caught", "exceptions")
def throw_before_first_yield_is_caught(k: Any) -> None:
    source = """
    .func gen 0 1
        TRY handler
        CONST 'first'
        YIELD
        POP
        CONST 'second'
        RETURN
    handler:
        POP
        CONST 'recovered'
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == "first"
    assert g.throw(k.VelaException("x")) == "recovered"
    assert _stop(lambda: _next(g)) == 0


@_case("throw_generatorexit_uncaught_propagates", "exceptions")
def throw_generatorexit_uncaught_propagates(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    _raises(k.GeneratorExit, lambda: g.throw(k.GeneratorExit()))
    assert _stop(lambda: _next(g)) is None


@_case("exception_from_callee_propagates_out_of_generator", "exceptions")
def exception_from_callee_propagates_out_of_generator(k: Any) -> None:
    source = """
    .func boom 0 0
        CONST 'deep'
        THROW
        RETURN

    .func gen 0 1
        CONST 1
        YIELD
        POP
        CALL boom 0
        POP
        CONST 2
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    caught = _raises(k.VelaException, lambda: g.send(None))
    assert caught.value == "deep"
    assert _stop(lambda: _next(g)) is None


@_case("exception_from_callee_caught_inside_generator", "exceptions")
def exception_from_callee_caught_inside_generator(k: Any) -> None:
    source = """
    .func boom 0 0
        CONST 'deep'
        THROW
        RETURN

    .func gen 0 1
        TRY handler
        CONST 1
        YIELD
        POP
        CALL boom 0
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 'recovered'
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    assert g.send(None) == "recovered"
    assert _stop(lambda: _next(g)) == 0


@_case("throw_payload_list_identity_preserved", "exceptions")
def throw_payload_list_identity_preserved(k: Any) -> None:
    source = """
    .func gen 2 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN
    handler:
        STORE_LOCAL 1
        LOAD_LOCAL 0
        LOAD_LOCAL 1
        APPEND
        RERAISE
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks, None))
    assert _next(g) == 1
    payload = [1, 2, 3]
    exc = k.VelaException(payload)
    caught = _raises(k.VelaException, lambda: g.throw(exc))
    assert caught is exc
    assert caught.value is payload
    assert marks == [payload]
    assert marks[0] is payload
    assert _stop(lambda: _next(g)) is None


@_case("handler_stack_truncated_on_throw_at_yield", "exceptions")
def handler_stack_truncated_on_throw_at_yield(k: Any) -> None:
    source = """
    .func gen 0 1
        TRY handler
        CONST 111
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN
    handler:
        STORE_LOCAL 0
        LIST 0
        LEN
        LOAD_LOCAL 0
        LIST 2
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    assert g.throw(k.VelaException(5)) == [0, 5]
    assert _stop(lambda: _next(g)) == 0


@_case("nested_try_inside_generator_on_throw", "exceptions")
def nested_try_inside_generator_on_throw(k: Any) -> None:
    source = """
    .func gen 0 2
        TRY outer
        TRY inner
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 3
        RETURN
    inner:
        POP
        CONST 'inner'
        THROW
    outer:
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST '1'
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    assert g.throw(k.VelaException(10)) == "inner1"
    assert _stop(lambda: _next(g)) == 0


@_case("return_inside_try_skips_generator_handler", "exceptions")
def return_inside_try_skips_generator_handler(k: Any) -> None:
    source = """
    .func gen 1 2
        TRY handler
        CONST 1
        YIELD
        POP
        LOAD_LOCAL 0
        CONST 'returned'
        APPEND
        CONST 9
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'handler'
        APPEND
        RERAISE
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert _next(g) == 1
    assert _stop(lambda: _next(g)) == 9
    assert marks == ["returned"]


# ---------------------------------------------------------------------------
# close and cleanup
# ---------------------------------------------------------------------------


@_case("close_on_created_never_runs_body", "close")
def close_on_created_never_runs_body(k: Any) -> None:
    source = """
    .func gen 1 1
        LOAD_LOCAL 0
        CONST 'run'
        APPEND
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert g.close() is None
    assert marks == []
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("close_runs_cleanup_and_returns_none", "close")
def close_runs_cleanup_and_returns_none(k: Any) -> None:
    source = """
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
    marks: list = []
    g = _gen(k, source, "cleanup", (marks,))
    assert _next(g) == 1
    assert g.close() is None
    assert marks == [99]
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("close_cleanup_may_raise_replacement", "close")
def close_cleanup_may_raise_replacement(k: Any) -> None:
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
    g = _gen(k, source, "gen", (marks,))
    assert _next(g) == 1
    caught = _raises(k.VelaException, g.close)
    assert caught.value == "cleanup failed"
    assert marks == ["cleanup"]
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("close_handler_swallows_and_returns", "close")
def close_handler_swallows_and_returns(k: Any) -> None:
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
        CONST 5
        APPEND
        CONST 7
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert _next(g) == 1
    assert g.close() is None
    assert marks == [5]
    assert _stop(lambda: _next(g)) is None


@_case("close_handler_yields_is_protocol_error", "close")
def close_handler_yields_is_protocol_error(k: Any) -> None:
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
    g = _gen(k, source, "bad", (marks,))
    assert _next(g) == 1
    _raises(k.GeneratorProtocolError, g.close)
    assert marks == ["cleanup"]
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("close_twice_and_send_after_close", "close")
def close_twice_and_send_after_close(k: Any) -> None:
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
        CONST 'c'
        APPEND
        RERAISE
    """
    marks: list = []
    g = _gen(k, source, "gen", (marks,))
    assert _next(g) == 1
    assert g.close() is None
    assert g.close() is None
    assert marks == ["c"]
    assert _stop(lambda: g.send(None)) is None
    assert _stop(lambda: g.send(9)) is None


# ---------------------------------------------------------------------------
# errors
# ---------------------------------------------------------------------------


@_case("runtime_error_not_catchable_and_closes_generator", "errors")
def runtime_error_not_catchable_and_closes_generator(k: Any) -> None:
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
    g = _gen(k, source, "gen")
    assert _next(g) == 1
    _raises(k.VMError, lambda: g.send(None))
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("yield_from_non_iterable_is_uncatchable_vm_error", "errors")
def yield_from_non_iterable_is_uncatchable_vm_error(k: Any) -> None:
    source = """
    .func gen 0 1
        TRY handler
        CONST 5
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 'caught'
        RETURN
    """
    g = _gen(k, source, "gen")
    _raises(k.VMError, lambda: _next(g))
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_cycle_is_protocol_error", "errors")
def yield_from_cycle_is_protocol_error(k: Any) -> None:
    source = """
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
    vm = k.VM(k.assemble(source))
    holder: list = []
    first = vm.call("link", [holder])
    second = vm.call("loop", [first])
    holder.append(second)
    _raises(k.GeneratorProtocolError, lambda: _next(first))
    assert _stop(lambda: _next(first)) is None


@_case("close_on_created_then_throw_is_rejected_or_raises", "errors")
def close_on_created_then_throw_is_rejected_or_raises(k: Any) -> None:
    source = """
    .func gen 0 0
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen")
    assert g.close() is None
    exc = k.VelaException("after close")
    caught = _raises(k.VelaException, lambda: g.throw(exc))
    assert caught is exc


# ---------------------------------------------------------------------------
# yield from — generators
# ---------------------------------------------------------------------------


@_case("yield_from_generator_values_and_return", "delegation")
def yield_from_generator_values_and_return(k: Any) -> None:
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
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    assert g.send(None) == 2
    assert g.send(None) == 7
    assert _stop(lambda: _next(g)) == 0


@_case("yield_from_immediate_return_value", "delegation")
def yield_from_immediate_return_value(k: Any) -> None:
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
    g = _gen(k, source, "outer")
    assert _stop(lambda: _next(g)) == 42


@_case("yield_from_forwards_send", "delegation")
def yield_from_forwards_send(k: Any) -> None:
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
    g = _gen(k, source, "outer")
    assert _next(g) == 0
    assert _stop(lambda: g.send(7)) == 7


@_case("yield_from_forwards_throw_inner_catches", "delegation")
def yield_from_forwards_throw_inner_catches(k: Any) -> None:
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
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    assert g.throw(k.VelaException("e")) == 99
    assert _stop(lambda: _next(g)) == 100


@_case("yield_from_throw_uncaught_by_inner_caught_by_outer", "delegation")
def yield_from_throw_uncaught_by_inner_caught_by_outer(k: Any) -> None:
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
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    assert g.throw(k.VelaException("e")) == "outer-caught"
    assert _stop(lambda: _next(g)) == 0


@_case("yield_from_inner_returns_while_handling_throw", "delegation")
def yield_from_inner_returns_while_handling_throw(k: Any) -> None:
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
        CONST 42
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    assert g.throw(k.VelaException("e")) == 42
    assert _stop(lambda: _next(g)) == 0


@_case("yield_from_throw_uncaught_by_both_propagates", "delegation")
def yield_from_throw_uncaught_by_both_propagates(k: Any) -> None:
    source = """
    .func inner 0 1
        CONST 1
        YIELD
        POP
        CONST 2
        RETURN

    .func outer 0 0
        CALL inner 0
        YIELD_FROM
        RETURN
    """
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    exc = k.VelaException("e")
    caught = _raises(k.VelaException, lambda: g.throw(exc))
    assert caught is exc
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_exhausted_generator", "delegation")
def yield_from_exhausted_generator(k: Any) -> None:
    source = """
    .func inner 0 0
        CONST 5
        RETURN
        CONST 0
        YIELD

    .func outer 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        RETURN
    """
    vm = k.VM(k.assemble(source))
    finished = vm.call("inner", [])
    assert _stop(lambda: _next(finished)) == 5
    outer = vm.call("outer", [finished])
    assert _stop(lambda: _next(outer)) is None


@_case("yield_from_list_values_and_none_result", "delegation")
def yield_from_list_values_and_none_result(k: Any) -> None:
    source = """
    .func outer 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "outer", ([1, 2, 3],))
    assert _next(g) == 1
    assert g.send(None) == 2
    assert g.send(None) == 3
    assert g.send(None) is None
    assert _stop(lambda: _next(g)) == 0


@_case("yield_from_empty_list", "delegation")
def yield_from_empty_list(k: Any) -> None:
    source = """
    .func outer 0 0
        LIST 0
        YIELD_FROM
        CONST 5
        RETURN
    """
    g = _gen(k, source, "outer")
    assert _stop(lambda: _next(g)) == 5


@_case("yield_from_list_snapshot_is_fixed", "delegation")
def yield_from_list_snapshot_is_fixed(k: Any) -> None:
    source = """
    .func snap 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        RETURN
    """
    data = [1, 2, 3]
    g = _gen(k, source, "snap", (data,))
    assert _next(g) == 1
    data.append(4)
    data[1] = 99
    assert _next(g) == 2
    assert _next(g) == 3
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_list_send_non_none_is_protocol_error", "delegation")
def yield_from_list_send_non_none_is_protocol_error(k: Any) -> None:
    source = """
    .func outer 0 0
        CONST 1
        CONST 2
        LIST 2
        YIELD_FROM
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    _raises(k.GeneratorProtocolError, lambda: g.send(9))
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_list_throw_delivered_at_outer", "delegation")
def yield_from_list_throw_delivered_at_outer(k: Any) -> None:
    source = """
    .func outer 0 1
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
        CONST 'caught'
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    assert g.throw(k.VelaException("e")) == "caught"
    assert _stop(lambda: _next(g)) == 0


# ---------------------------------------------------------------------------
# yield from — cleanup and close forwarding
# ---------------------------------------------------------------------------


@_case("yield_from_list_close_runs_outer_cleanup", "close")
def yield_from_list_close_runs_outer_cleanup(k: Any) -> None:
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
    g = _gen(k, source, "outer", (marks,))
    assert _next(g) == 1
    assert g.close() is None
    assert marks == ["outer"]
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_close_runs_inner_then_outer", "close")
def yield_from_close_runs_inner_then_outer(k: Any) -> None:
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
    g = _gen(k, source, "outer", (marks,))
    assert _next(g) == 1
    assert g.close() is None
    assert marks == ["inner", "outer"]
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_three_level_close_order", "nested")
def yield_from_three_level_close_order(k: Any) -> None:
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

    .func mid 1 2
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
        CONST 'mid'
        APPEND
        RERAISE

    .func outer 1 2
        TRY handler
        LOAD_LOCAL 0
        CALL mid 1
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
    g = _gen(k, source, "outer", (marks,))
    assert _next(g) == 1
    assert g.close() is None
    assert marks == ["inner", "mid", "outer"]
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_close_inner_ignores_genexit", "close")
def yield_from_close_inner_ignores_genexit(k: Any) -> None:
    source = """
    .func inner 1 1
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST 'inner-yield'
        APPEND
        CONST 2
        YIELD
        POP
        CONST 0
        RETURN

    .func outer 1 1
        LOAD_LOCAL 0
        CALL inner 1
        YIELD_FROM
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "outer", (marks,))
    assert _next(g) == 1
    _raises(k.GeneratorProtocolError, g.close)
    assert marks == ["inner-yield"]
    assert _stop(lambda: _next(g)) is None
    assert g.close() is None


@_case("yield_from_inner_cleanup_replacement_propagates", "delegation")
def yield_from_inner_cleanup_replacement_propagates(k: Any) -> None:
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
        CONST 'inner-cleanup'
        APPEND
        CONST 'inner failed'
        THROW

    .func outer 1 1
        LOAD_LOCAL 0
        CALL inner 1
        YIELD_FROM
        POP
        CONST 0
        RETURN
    """
    marks: list = []
    g = _gen(k, source, "outer", (marks,))
    assert _next(g) == 1
    caught = _raises(k.VelaException, g.close)
    assert caught.value == "inner failed"
    assert marks == ["inner-cleanup"]
    assert _stop(lambda: _next(g)) is None


@_case("yield_from_nested_three_level_values", "nested")
def yield_from_nested_three_level_values(k: Any) -> None:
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

    .func mid 0 1
        CALL inner 0
        YIELD_FROM
        CONST 1
        ADD
        RETURN

    .func outer 0 1
        CALL mid 0
        YIELD_FROM
        YIELD
        POP
        CONST 0
        RETURN
    """
    g = _gen(k, source, "outer")
    assert _next(g) == 1
    assert g.send(None) == 2
    assert g.send(None) == 8
    assert _stop(lambda: _next(g)) == 0


# ---------------------------------------------------------------------------
# independent generators
# ---------------------------------------------------------------------------


@_case("two_generators_are_independent", "state")
def two_generators_are_independent(k: Any) -> None:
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
    vm = k.VM(k.assemble(source))
    first = vm.call("countdown", [3])
    second = vm.call("countdown", [2])
    assert _next(first) == 3
    assert _next(second) == 2
    assert _next(first) == 2
    assert _next(second) == 1
    assert _next(first) == 1
    assert _stop(lambda: _next(second)) == 2
    assert _stop(lambda: _next(first)) == 3


@_case("generator_frames_survive_deep_call_activity", "state")
def generator_frames_survive_deep_call_activity(k: Any) -> None:
    source = """
    .func fib 1 2
        LOAD_LOCAL 0
        CONST 2
        LT
        JZ recurse
        LOAD_LOCAL 0
        RETURN
    recurse:
        LOAD_LOCAL 0
        CONST 1
        SUB
        CALL fib 1
        STORE_LOCAL 1
        LOAD_LOCAL 0
        CONST 2
        SUB
        CALL fib 1
        LOAD_LOCAL 1
        ADD
        RETURN

    .func gen 1 2
        LOAD_LOCAL 0
        STORE_LOCAL 1
    loop:
        LOAD_LOCAL 1
        CONST 3
        LT
        JZ done
        LOAD_LOCAL 1
        CALL fib 1
        YIELD
        POP
        LOAD_LOCAL 1
        CONST 1
        ADD
        STORE_LOCAL 1
        JMP loop
    done:
        CONST 0
        RETURN
    """
    g = _gen(k, source, "gen", (0,))
    assert _next(g) == 0
    assert _next(g) == 1
    assert _next(g) == 1
    assert _stop(lambda: _next(g)) == 0
