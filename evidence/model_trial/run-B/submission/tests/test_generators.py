"""Regression tests for Kestrel generator support (docs/SPEC.md sections 5-6).

These tests use only the public API: assembly, ``VM.call`` and the documented
generator protocol (``send`` / ``throw`` / ``close`` / iteration).  They cover
values sent into suspended generators, ``YIELD_FROM`` return values, cleanup
on ``close()``, exception delivery, list delegation and protocol misuse.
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


def build_vm(source: str) -> VM:
    """Assemble ``source`` and return a VM for it."""
    return VM(assemble(source))


# ---------------------------------------------------------------------------
# YIELD: values in and out
# ---------------------------------------------------------------------------


def test_yield_receives_sent_values() -> None:
    """Values passed to send() become the result of the suspended YIELD."""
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
    gen = build_vm(source).call("echo", [])
    assert next(gen) == 0
    assert gen.send(10) == 11
    assert gen.send(20) == 30
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_yield_preserves_operand_stack_and_delivers_zero() -> None:
    """The operand stack survives suspension and zero is a real sent value."""
    source = """
    .func stack 0 0
        CONST 5
        CONST none
        YIELD
        ADD
        RETURN

    .func zero 0 1
        CONST 0
        YIELD
        CONST 1
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    """
    vm = build_vm(source)
    gen = vm.call("stack", [])
    assert next(gen) is None
    with pytest.raises(StopIteration) as info:
        gen.send(2)
    assert info.value.value == 7

    gen = vm.call("zero", [])
    assert next(gen) == 0
    assert gen.send(0) == 1
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_send_is_forwarded_through_yield_from() -> None:
    """send() on a delegating generator reaches the active delegate."""
    source = """
    .func inner 0 2
        CONST 1
        YIELD
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 100
        ADD
        YIELD
        POP
        CONST 7
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        RETURN
    """
    gen = build_vm(source).call("outer", [])
    assert next(gen) == 1
    assert gen.send(5) == 105
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 7


# ---------------------------------------------------------------------------
# YIELD_FROM: return values and nesting
# ---------------------------------------------------------------------------


def test_yield_from_evaluates_to_delegate_return_value() -> None:
    """The yield-from expression receives the delegate's RETURN value."""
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

    .func passthrough 0 1
        CALL inner 0
        YIELD_FROM
        RETURN

    .func compute 0 2
        CALL inner 0
        YIELD_FROM
        CONST 10
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    """
    vm = build_vm(source)
    gen = vm.call("passthrough", [])
    assert next(gen) == 1
    assert next(gen) == 2
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 7

    gen = vm.call("compute", [])
    assert next(gen) == 1
    assert next(gen) == 2
    assert next(gen) == 17
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_nested_yield_from_return_values() -> None:
    """Return values travel back up through every delegation level."""
    source = """
    .func leaf 0 1
        CONST 1
        YIELD
        POP
        CONST 5
        RETURN

    .func middle 0 1
        CALL leaf 0
        YIELD_FROM
        CONST 1
        ADD
        RETURN

    .func top 0 1
        CALL middle 0
        YIELD_FROM
        CONST 10
        ADD
        RETURN
    """
    gen = build_vm(source).call("top", [])
    assert next(gen) == 1
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 16


def test_yield_from_delegate_that_returns_without_yielding() -> None:
    """A delegate that completes immediately still supplies its return value."""
    source = """
    .func inner 0 1
        CONST 7
        RETURN
        YIELD

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        CONST 1
        ADD
        RETURN
    """
    gen = build_vm(source).call("outer", [])
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 8


def test_yield_from_closed_delegate_completes_with_none() -> None:
    """A delegate that is already closed contributes a None result."""
    source = """
    .func inner 0 1
        CONST 1
        YIELD
        POP
        CONST 7
        RETURN

    .func outer 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        RETURN
    """
    vm = build_vm(source)
    delegate = vm.call("inner", [])
    assert next(delegate) == 1
    with pytest.raises(StopIteration) as info:
        next(delegate)
    assert info.value.value == 7
    gen = vm.call("outer", [delegate])
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None

    delegate = vm.call("inner", [])
    assert next(delegate) == 1
    assert delegate.close() is None
    gen = vm.call("outer", [delegate])
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_yield_from_list_yields_snapshot_in_order() -> None:
    """A list delegate yields a snapshot and completes with None."""
    source = """
    .func lists 1 1
        LOAD_LOCAL 0
        YIELD_FROM
        RETURN

    .func empty 0 2
        LIST 0
        YIELD_FROM
        YIELD
        POP
        CONST 0
        RETURN
    """
    vm = build_vm(source)
    data = [1, 2, 3]
    gen = vm.call("lists", [data])
    assert next(gen) == 1
    data.append(4)
    data[1] = 99
    assert gen.send(None) == 2
    assert gen.send(None) == 3
    with pytest.raises(StopIteration) as info:
        gen.send(None)
    assert info.value.value is None

    gen = vm.call("empty", [])
    assert next(gen) is None
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_yield_from_list_rejects_non_none_send() -> None:
    """Sending a non-None value into a list delegation is a protocol error."""
    source = """
    .func lists 0 2
        TRY handler
        CONST 1
        CONST 2
        LIST 2
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        STORE_LOCAL 0
        CONST "caught"
        YIELD
        POP
        CONST 0
        RETURN
    """
    gen = build_vm(source).call("lists", [])
    assert next(gen) == 1
    with pytest.raises(GeneratorProtocolError):
        gen.send(5)
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_yield_from_list_throw_and_close_deliver_at_site() -> None:
    """throw() and close() end a list delegation at the YIELD_FROM site."""
    throw_source = """
    .func lists 0 2
        TRY handler
        CONST 1
        CONST 2
        LIST 2
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 100
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    """
    gen = build_vm(throw_source).call("lists", [])
    assert next(gen) == 1
    assert gen.throw(VelaException(7)) == 107
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0

    close_source = """
    .func lists 1 2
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
        CONST "closed"
        APPEND
        RERAISE
    """
    marks: list = []
    gen = build_vm(close_source).call("lists", [marks])
    assert next(gen) == 1
    assert gen.close() is None
    assert marks == ["closed"]
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


# ---------------------------------------------------------------------------
# close() and cleanup
# ---------------------------------------------------------------------------


def test_close_runs_cleanup_handler() -> None:
    """close() injects GeneratorExit so a handler can record cleanup."""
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
    gen = build_vm(source).call("cleanup", [marks])
    assert next(gen) == 1
    assert gen.close() is None
    assert marks == [99]
    assert gen.close() is None
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_close_runs_nested_delegation_cleanup_in_order() -> None:
    """Closing a delegating generator cleans up delegates from inside out."""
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
        CONST "inner"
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
        CONST "outer"
        APPEND
        RERAISE
    """
    marks: list = []
    gen = build_vm(source).call("outer", [marks])
    assert next(gen) == 1
    assert gen.close() is None
    assert marks == ["inner", "outer"]
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_close_handler_may_swallow_exit() -> None:
    """A handler that catches GeneratorExit and returns ends close cleanly."""
    source = """
    .func swallow 1 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST "swallowed"
        APPEND
        CONST 42
        RETURN
    """
    marks: list = []
    gen = build_vm(source).call("swallow", [marks])
    assert next(gen) == 1
    assert gen.close() is None
    assert marks == ["swallowed"]
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_close_rejects_handler_that_yields() -> None:
    """A handler that yields while being closed is a protocol error."""
    source = """
    .func bad 0 1
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 9
        YIELD
        POP
        RERAISE
    """
    gen = build_vm(source).call("bad", [])
    assert next(gen) == 1
    with pytest.raises(GeneratorProtocolError, match="generator ignored GeneratorExit"):
        gen.close()
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_close_propagates_handler_failure() -> None:
    """A cleanup handler that throws a different exception surfaces it."""
    source = """
    .func failing 1 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        LOAD_LOCAL 0
        CONST "cleanup failed"
        APPEND
        LOAD_LOCAL 0
        CONST 0
        GET
        THROW
    """
    marks: list = []
    gen = build_vm(source).call("failing", [marks])
    assert next(gen) == 1
    with pytest.raises(VelaException) as info:
        gen.close()
    assert info.value.value == "cleanup failed"
    assert marks == ["cleanup failed"]
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_delegation_close_failure_and_ignored_exit() -> None:
    """Delegate cleanup failures reach the outer generator; ignored exits fail."""
    failure_source = """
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
        CONST "inner failed"
        APPEND
        LOAD_LOCAL 0
        CONST 0
        GET
        THROW

    .func outer 1 2
        LOAD_LOCAL 0
        CALL inner 1
        YIELD_FROM
        RETURN
    """
    marks: list = []
    gen = build_vm(failure_source).call("outer", [marks])
    assert next(gen) == 1
    with pytest.raises(VelaException) as info:
        gen.close()
    assert info.value.value == "inner failed"
    assert marks == ["inner failed"]
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None

    ignore_source = """
    .func inner 1 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        POP
        CONST 5
        YIELD
        POP
        RERAISE

    .func outer 1 2
        LOAD_LOCAL 0
        CALL inner 1
        YIELD_FROM
        RETURN
    """
    marks = []
    gen = build_vm(ignore_source).call("outer", [marks])
    assert next(gen) == 1
    with pytest.raises(GeneratorProtocolError):
        gen.close()
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


# ---------------------------------------------------------------------------
# throw() and exception delivery
# ---------------------------------------------------------------------------


def test_throw_is_caught_inside_generator() -> None:
    """throw() delivers an exception at the suspension point for TRY to catch."""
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
    gen = build_vm(source).call("catcher", [])
    assert next(gen) == 1
    assert gen.throw(VelaException(5)) == 105
    assert gen.send(7) == 12
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_throw_uncaught_propagates_and_closes() -> None:
    """An uncaught thrown exception escapes and closes the generator."""
    source = """
    .func simple 0 1
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    vm = build_vm(source)
    gen = vm.call("simple", [])
    assert next(gen) == 1
    exc = VelaException("boom")
    with pytest.raises(VelaException) as info:
        gen.throw(exc)
    assert info.value is exc
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None
    with pytest.raises(VelaException) as info:
        gen.throw(exc)
    assert info.value is exc


def test_throw_accepts_generator_exit_instance() -> None:
    """GeneratorExit is a VelaException and can be delivered with throw()."""
    source = """
    .func simple 0 1
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    gen = build_vm(source).call("simple", [])
    assert next(gen) == 1
    exc = GeneratorExit()
    assert isinstance(exc, VelaException)
    with pytest.raises(GeneratorExit) as info:
        gen.throw(exc)
    assert info.value is exc
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_delegation_forwards_throw_to_delegate_handler() -> None:
    """throw() on a delegating generator is delivered to the delegate."""
    source = """
    .func inner 0 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 0
        RETURN
    handler:
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 100
        ADD
        YIELD
        POP
        CONST 0
        RETURN

    .func outer 0 1
        CALL inner 0
        YIELD_FROM
        RETURN
    """
    gen = build_vm(source).call("outer", [])
    assert next(gen) == 1
    assert gen.throw(VelaException(5)) == 105
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_throw_crosses_delegation_into_outer_handler() -> None:
    """An uncaught delegate exception is raised at the outer YIELD_FROM."""
    source = """
    .func inner 0 1
        CONST 1
        YIELD
        POP
        CONST "boom"
        THROW

    .func outer 0 2
        TRY handler
        CALL inner 0
        YIELD_FROM
        POP
        CONST 0
        RETURN
    handler:
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST "!"
        ADD
        YIELD
        POP
        CONST 0
        RETURN
    """
    gen = build_vm(source).call("outer", [])
    assert next(gen) == 1
    assert gen.send(None) == "boom!"
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


# ---------------------------------------------------------------------------
# protocol states, laziness, errors and reentrancy
# ---------------------------------------------------------------------------


def test_generator_protocol_state_validation() -> None:
    """created/closed/suspended transitions follow the documented protocol."""
    source = """
    .func mark 1 2
        LOAD_LOCAL 0
        CONST "ran"
        APPEND
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN
    """
    vm = build_vm(source)

    marks: list = []
    gen = vm.call("mark", [marks])
    with pytest.raises(TypeError):
        gen.send(5)
    assert marks == []
    assert next(gen) == 1
    assert marks == ["ran"]
    with pytest.raises(StopIteration) as info:
        gen.send(None)
    assert info.value.value == 0
    with pytest.raises(StopIteration) as info:
        gen.send(None)
    assert info.value.value is None

    marks = []
    gen = vm.call("mark", [marks])
    exc = VelaException("early")
    with pytest.raises(VelaException) as info:
        gen.throw(exc)
    assert info.value is exc
    assert marks == []
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None

    marks = []
    gen = vm.call("mark", [marks])
    with pytest.raises(TypeError):
        gen.throw(ValueError("not a VelaException"))
    assert marks == []
    assert next(gen) == 1
    assert marks == ["ran"]

    marks = []
    gen = vm.call("mark", [marks])
    assert gen.close() is None
    assert marks == []
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_created_generator_is_lazy_and_iterable() -> None:
    """A generator body does not run until resumed; it is its own iterator."""
    source = """
    .func lazy 1 1
        LOAD_LOCAL 0
        CONST "started"
        APPEND
        CONST 1
        YIELD
        POP
        CONST 2
        YIELD
        POP
        CONST 0
        RETURN
    """
    marks: list = []
    gen = build_vm(source).call("lazy", [marks])
    assert marks == []
    assert iter(gen) is gen
    assert next(gen) == 1
    assert marks == ["started"]
    assert list(gen) == [2]
    assert list(gen) == []
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_call_to_generator_function_returns_generator_object() -> None:
    """CALL pushes a fresh generator object instead of running the body."""
    source = """
    .func make 0 1
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN

    .func main 0 1
        CALL make 0
        RETURN
    """
    gen = build_vm(source).call("main", [])
    assert next(gen) == 1
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value == 0


def test_runtime_errors_are_not_catchable_in_generators() -> None:
    """VMError and invalid YIELD_FROM targets bypass TRY and close the generator."""
    bad_add_source = """
    .func bad 0 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST "a"
        CONST 1
        ADD
        RETURN
    handler:
        STORE_LOCAL 0
        CONST "caught"
        YIELD
        POP
        CONST 0
        RETURN
    """
    gen = build_vm(bad_add_source).call("bad", [])
    assert next(gen) == 1
    with pytest.raises(VMError):
        gen.send(None)
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None

    bad_target_source = """
    .func bad 0 2
        TRY handler
        CONST 1
        YIELD
        POP
        CONST 5
        YIELD_FROM
        RETURN
    handler:
        STORE_LOCAL 0
        CONST "caught"
        YIELD
        POP
        CONST 0
        RETURN
    """
    gen = build_vm(bad_target_source).call("bad", [])
    assert next(gen) == 1
    with pytest.raises(VMError, match="YIELD_FROM expects a generator or a list"):
        gen.send(None)
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_reentrant_yield_from_cycle_is_protocol_error() -> None:
    """Delegating to a generator that is already running is a protocol error."""
    source = """
    .func self_delegate 1 1
        LOAD_LOCAL 0
        CONST 0
        GET
        YIELD_FROM
        RETURN
    """
    vm = build_vm(source)
    box: list = [None]
    gen = vm.call("self_delegate", [box])
    box[0] = gen
    with pytest.raises(GeneratorProtocolError):
        next(gen)
    with pytest.raises(StopIteration) as info:
        next(gen)
    assert info.value.value is None


def test_generator_objects_are_truthy_and_compare_by_identity() -> None:
    """Generators are truthy values and equal only by identity."""
    source = """
    .func make 0 1
        CONST 1
        YIELD
        POP
        CONST 0
        RETURN

    .func truthy 1 1
        LOAD_LOCAL 0
        JZ no
        CONST 1
        RETURN
    no:
        CONST 0
        RETURN

    .func same 2 2
        LOAD_LOCAL 0
        LOAD_LOCAL 1
        EQ
        RETURN
    """
    vm = build_vm(source)
    first = vm.call("make", [])
    second = vm.call("make", [])
    assert vm.call("truthy", [first]) == 1
    assert vm.call("same", [first, first]) is True
    assert vm.call("same", [first, second]) is False
    assert next(first) == 1
    assert next(second) == 1
