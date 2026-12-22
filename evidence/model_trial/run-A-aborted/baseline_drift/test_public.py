"""Public acceptance tests for the Kestrel virtual machine.

These tests cover the existing language/runtime contract (assembler, base
instructions, functions, lists and the ``TRY``/``THROW`` exception system).
They are protected: their SHA-256 is checked by the hidden verifier, and they
must stay green for any valid submission.  Generator behaviour is covered by
the hidden verifier and by the regression tests you add yourself.
"""

from __future__ import annotations

import pytest

from kestrel import (
    VM,
    AssembleError,
    Function,
    GeneratorExit,
    GeneratorProtocolError,
    KestrelError,
    Program,
    VelaException,
    VMError,
    assemble,
)


def run(source: str, function: str = "main", args: tuple = ()) -> object:
    """Assemble ``source`` and call ``function`` with ``args``."""
    return VM(assemble(source)).call(function, list(args))


def main_source(body: str, nlocals: int = 0) -> str:
    """Wrap an instruction body in a zero-argument ``main`` function."""
    return f".func main 0 {nlocals}\n{body}\n"


# ---------------------------------------------------------------------------
# base instruction set
# ---------------------------------------------------------------------------


def test_arithmetic_and_negation() -> None:
    source = main_source(
        """
        CONST 7
        CONST 5
        ADD
        CONST 2
        MUL
        CONST 3
        SUB
        RETURN
        """
    )
    assert run(source) == 21
    assert run(main_source("CONST 9\nNEG\nRETURN")) == -9
    assert run(main_source("CONST -4\nCONST -6\nSUB\nRETURN")) == 2


def test_string_concatenation_and_literals() -> None:
    source = main_source(
        """
        CONST 'ke'
        CONST "strel"
        ADD
        RETURN
        """
    )
    assert run(source) == "kestrel"
    escaped = main_source("CONST \"a\\tb\\n\"\nRETURN")
    assert run(escaped) == "a\tb\n"
    assert run(main_source("CONST ''\nRETURN")) == ""


def test_strict_equality_semantics() -> None:
    assert run(main_source("CONST 1\nCONST 1\nEQ\nRETURN")) is True
    assert run(main_source("CONST 1\nCONST true\nEQ\nRETURN")) is False
    assert run(main_source("CONST 0\nCONST false\nEQ\nRETURN")) is False
    assert run(main_source("CONST none\nCONST none\nEQ\nRETURN")) is True
    assert run(main_source("CONST none\nCONST 0\nEQ\nRETURN")) is False
    assert run(main_source("CONST 'a'\nCONST 'a'\nEQ\nRETURN")) is True
    assert run(main_source("CONST 2\nCONST 2\nLT\nRETURN")) is False
    assert run(main_source("CONST 2\nCONST 3\nLT\nRETURN")) is True
    assert run(main_source("CONST 2\nCONST 2\nLE\nRETURN")) is True


def test_truthiness_branches() -> None:
    def classify(value: str) -> int:
        source = main_source(
            f"""
            {value}
            JZ falsy
            CONST 1
            RETURN
            falsy:
            CONST 0
            RETURN
            """
        )
        return run(source)  # type: ignore[return-value]

    for falsy in ("CONST 0", "CONST none", "CONST false", "CONST ''", "LIST 0"):
        assert classify(falsy) == 0
    for truthy in ("CONST 1", "CONST true", "CONST 'x'", "CONST 1\nLIST 1"):
        assert classify(truthy) == 1


def test_not_and_jump_if_not_zero() -> None:
    source = main_source(
        """
        CONST 0
        JNZ bad
        CONST 5
        NOT
        JNZ bad
        CONST 42
        RETURN
        bad:
        CONST -1
        RETURN
        """
    )
    assert run(source) == 42


def test_locals_default_to_none_and_store() -> None:
    source = main_source("LOAD_LOCAL 1\nRETURN", nlocals=2)
    assert run(source) is None
    source = main_source(
        """
        CONST 11
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 4
        ADD
        RETURN
        """,
        nlocals=1,
    )
    assert run(source) == 15


def test_arguments_and_recursive_factorial() -> None:
    source = """
    .func fact 1 1
        LOAD_LOCAL 0
        CONST 1
        LE
        JZ recurse
        CONST 1
        RETURN
    recurse:
        LOAD_LOCAL 0
        LOAD_LOCAL 0
        CONST 1
        SUB
        CALL fact 1
        MUL
        RETURN
    """
    vm = VM(assemble(source))
    assert vm.call("fact", [0]) == 1
    assert vm.call("fact", [6]) == 720


def test_fibonacci_two_calls_and_local_state() -> None:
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
    """
    vm = VM(assemble(source))
    assert vm.call("fib", [10]) == 55
    assert vm.call("fib", [15]) == 610


def test_forward_reference_between_functions() -> None:
    source = """
    .func main 0 0
        CONST 4
        CALL twice 1
        RETURN

    .func twice 1 1
        LOAD_LOCAL 0
        CONST 2
        MUL
        RETURN
    """
    assert run(source) == 8


def test_lists_construction_indexing_and_mutation() -> None:
    source = main_source(
        """
        CONST 10
        CONST 20
        CONST 30
        LIST 3
        STORE_LOCAL 0
        LOAD_LOCAL 0
        CONST 1
        GET
        STORE_LOCAL 1
        LOAD_LOCAL 0
        CONST 1
        CONST 99
        SET
        LOAD_LOCAL 0
        CONST 40
        APPEND
        LOAD_LOCAL 0
        LEN
        LOAD_LOCAL 0
        CONST 1
        GET
        LOAD_LOCAL 1
        LIST 3
        RETURN
        """,
        nlocals=2,
    )
    assert run(source) == [4, 99, 20]


def test_list_identity_in_equality_and_arguments() -> None:
    source = """
    .func same 2 2
        LOAD_LOCAL 0
        LOAD_LOCAL 0
        EQ
        LOAD_LOCAL 0
        LOAD_LOCAL 1
        EQ
        LIST 2
        RETURN
    """
    vm = VM(assemble(source))
    shared = [1, 2]
    assert vm.call("same", [shared, shared]) == [True, True]
    assert vm.call("same", [[1, 2], [1, 2]]) == [True, False]


def test_list_argument_is_mutated_in_place() -> None:
    source = """
    .func main 1 1
        LOAD_LOCAL 0
        CONST 7
        APPEND
        LOAD_LOCAL 0
        RETURN
    """
    target: list = []
    assert run(source, "main", (target,)) is target
    assert target == [7]


def test_stack_ops_dup_and_pop() -> None:
    source = main_source(
        """
        CONST 3
        DUP
        ADD
        CONST 100
        POP
        RETURN
        """
    )
    assert run(source) == 6


# ---------------------------------------------------------------------------
# exceptions
# ---------------------------------------------------------------------------


def test_throw_is_caught_and_handler_receives_payload() -> None:
    source = main_source(
        """
        TRY handler
        CONST 'boom'
        THROW
        CONST 0
        RETURN
        handler:
        RETURN
        """
    )
    assert run(source) == "boom"


def test_handler_truncates_operand_stack_to_try_depth() -> None:
    source = main_source(
        """
        TRY handler
        CONST 222
        CONST 'boom'
        THROW
        handler:
        STORE_LOCAL 0
        LIST 0
        LEN
        LOAD_LOCAL 0
        LIST 2
        RETURN
        """,
        nlocals=1,
    )
    assert run(source) == [0, "boom"]


def test_uncaught_throw_escapes_the_vm_with_payload() -> None:
    source = main_source(
        """
        CONST 12345
        THROW
        """
    )
    with pytest.raises(VelaException) as info:
        run(source)
    assert info.value.value == 12345
    assert isinstance(info.value, KestrelError)


def test_exception_crosses_call_boundary_into_caller_handler() -> None:
    source = """
    .func boom 0 0
        CONST 'deep'
        THROW
        RETURN

    .func main 0 1
        TRY handler
        CALL boom 0
        CONST 0
        RETURN
    handler:
        STORE_LOCAL 0
        CONST 'caught'
        LOAD_LOCAL 0
        LIST 2
        RETURN
    """
    assert run(source) == ["caught", "deep"]


def test_handler_in_callee_does_not_reach_caller_handler() -> None:
    source = """
    .func inner 0 0
        TRY handler
        CONST 'inner-boom'
        THROW
        handler:
        RETURN

    .func main 0 1
        TRY outer
        CALL inner 0
        RETURN
    outer:
        STORE_LOCAL 0
        CONST 'outer'
        LOAD_LOCAL 0
        LIST 2
        RETURN
    """
    assert run(source) == "inner-boom"


def test_nested_try_and_reraise_to_outer_handler() -> None:
    source = main_source(
        """
        TRY outer
        TRY inner
        CONST 'first'
        THROW
        inner:
        POP
        CONST 'second'
        THROW
        outer:
        CONST 'outer'
        LIST 2
        RETURN
        """
    )
    assert run(source) == ["second", "outer"]


def test_reraise_preserves_the_original_payload() -> None:
    source = main_source(
        """
        TRY outer
        TRY inner
        CONST 77
        THROW
        inner:
        POP
        RERAISE
        outer:
        RETURN
        """
    )
    assert run(source) == 77


def test_handler_may_throw_a_different_value() -> None:
    source = main_source(
        """
        TRY handler
        CONST 'first'
        THROW
        handler:
        POP
        CONST 'replacement'
        THROW
        """
    )
    with pytest.raises(VelaException) as info:
        run(source)
    assert info.value.value == "replacement"


def test_end_try_removes_handler_on_normal_path() -> None:
    source = main_source(
        """
        TRY handler
        CONST 1
        END_TRY
        POP
        CONST 'after'
        THROW
        handler:
        CONST 'handled'
        RETURN
        """
    )
    with pytest.raises(VelaException) as info:
        run(source)
    assert info.value.value == "after"


def test_return_inside_try_skips_handler() -> None:
    source = main_source(
        """
        TRY handler
        CONST 31
        RETURN
        handler:
        CONST 0
        RETURN
        """
    )
    assert run(source) == 31


def test_reraise_outside_handler_is_a_vm_error() -> None:
    with pytest.raises(VMError, match="RERAISE"):
        run(main_source("RERAISE"))


def test_end_try_without_try_is_a_vm_error() -> None:
    with pytest.raises(VMError, match="END_TRY"):
        run(main_source("END_TRY"))


def test_caught_list_payload_keeps_identity() -> None:
    source = """
    .func main 1 1
        TRY handler
        LOAD_LOCAL 0
        THROW
        handler:
        CONST 9
        APPEND
        CONST 0
        RETURN
    """
    payload: list = []
    assert run(source, "main", (payload,)) == 0
    assert payload == [9]


# ---------------------------------------------------------------------------
# assembler and VM error handling
# ---------------------------------------------------------------------------


def test_assembler_marks_generator_functions() -> None:
    program = assemble(
        """
        .func plain 0 0
            CONST 1
            RETURN

        .func lazy 0 0
            CONST 1
            YIELD
            POP
            CONST 0
            RETURN
        """
    )
    assert isinstance(program, Program)
    assert isinstance(program.functions["plain"], Function)
    assert program.functions["plain"].is_generator is False
    assert program.functions["lazy"].is_generator is True
    assert program.functions["lazy"].arity == 0
    assert program.functions["lazy"].nlocals == 0


def test_assembler_rejects_malformed_sources() -> None:
    cases = [
        "",
        "CONST 1",
        ".func\n    CONST 1\n    RETURN\n",
        ".func 9bad 0 0\n    CONST 1\n    RETURN\n",
        ".func f 2 1\n    CONST 1\n    RETURN\n",
        ".func f 0 0\n    CONST 1\n    RETURN\n.func f 0 0\n    CONST 2\n    RETURN\n",
        ".func f 0 0\n    NOPE\n    RETURN\n",
        ".func f 0 1\n    LOAD_LOCAL 1\n    RETURN\n",
        ".func f 0 0\n    JMP nowhere\n    RETURN\n",
        ".func f 0 0\n    CONST 1\n    RETURN\nend:\n",
        ".func f 0 0\n    CONST 1\n    RETURN\n" + "lab:\n    JMP lab\nlab:\n    RETURN\n",
        ".func f 0 0\n    CONST bogus\n    RETURN\n",
        ".func f 0 0\n    LIST -1\n    RETURN\n",
        ".func f 0 0\n    CONST 1\n    RETURN\n    EXTRA 3\n",
        ".func f 0 0\n    CALL missing 0\n    RETURN\n",
        ".func f 1 1\n    CONST 1\n    RETURN\n.func g 0 0\n    CALL f 0\n    RETURN\n",
        ".func f 0 0\n    CONST 'unterminated\n    RETURN\n",
        ".func f 0 0\n    POP\n    JMP extra\n    RETURN\n",
        ".func f 0 0\n    TRY missing\n    RETURN\n",
    ]
    for source in cases:
        with pytest.raises(AssembleError):
            assemble(source)


def test_assemble_requires_a_string() -> None:
    with pytest.raises(TypeError):
        assemble(None)  # type: ignore[arg-type]


def test_vm_call_validates_name_and_arity() -> None:
    program = assemble(".func one 1 1\n    LOAD_LOCAL 0\n    RETURN\n")
    vm = VM(program)
    with pytest.raises(VMError, match="unknown function"):
        vm.call("missing")
    with pytest.raises(VMError, match="expects 1 argument"):
        vm.call("one", [])
    with pytest.raises(VMError, match="expects 1 argument"):
        vm.call("one", [1, 2])


def test_vm_rejects_a_non_program_object() -> None:
    with pytest.raises(TypeError):
        VM("not a program")  # type: ignore[arg-type]


def test_operand_stack_underflow_is_a_vm_error() -> None:
    cases = [
        "POP",
        "DUP",
        "ADD",
        "RETURN",
        "STORE_LOCAL 0",
        "NOT",
        "LEN",
        "GET",
        "JZ x\nx:\nRETURN",
    ]
    for body in cases:
        locals_count = 1 if body.startswith("STORE_LOCAL") else 0
        with pytest.raises(VMError):
            run(main_source(body, nlocals=locals_count))


def test_type_errors_are_vm_errors() -> None:
    cases = [
        "CONST 'a'\nCONST 1\nADD\nRETURN",
        "CONST 'a'\nCONST 'b'\nSUB\nRETURN",
        "CONST true\nNEG\nRETURN",
        "CONST '2'\nCONST 3\nLT\nRETURN",
        "CONST 5\nLEN\nRETURN",
        "CONST 1\nCONST 0\nGET\nRETURN",
        "CONST 1\nCONST 0\nCONST 0\nSET\nRETURN",
        "CONST 1\nCONST 2\nAPPEND\nRETURN",
    ]
    for body in cases:
        with pytest.raises(VMError):
            run(main_source(body))


def test_list_index_out_of_range_is_a_vm_error() -> None:
    high = """
    .func main 1 1
        LOAD_LOCAL 0
        CONST 3
        GET
        RETURN
    """
    negative = """
    .func main 1 1
        LOAD_LOCAL 0
        CONST -1
        GET
        RETURN
    """
    with pytest.raises(VMError, match="out of range"):
        run(high, "main", ([1, 2, 3],))
    with pytest.raises(VMError, match="out of range"):
        run(negative, "main", ([1, 2, 3],))


def test_instruction_pointer_overrun_is_a_vm_error() -> None:
    with pytest.raises(VMError, match="instruction pointer"):
        run(".func main 0 0\n    CONST 1\n")


def test_call_depth_limit_is_guarded() -> None:
    source = """
    .func dive 0 0
        CALL dive 0
        RETURN
    """
    vm = VM(assemble(source))
    with pytest.raises(VMError, match="call depth"):
        vm.call("dive", [])


def test_strings_with_comment_characters_survive_assembly() -> None:
    source = main_source("CONST 'a#b;c'  # trailing comment\nRETURN")
    assert run(source) == "a#b;c"


def test_error_classes_share_a_base() -> None:
    for cls in (AssembleError, VMError, VelaException, GeneratorExit, GeneratorProtocolError):
        assert issubclass(cls, KestrelError)
    assert issubclass(GeneratorExit, VelaException)
    assert GeneratorExit().value is None
