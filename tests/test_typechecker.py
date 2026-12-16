"""
Tests for the best-effort static type checker (typechecker.py).
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from lexer import Lexer
from parser import Parser
from typechecker import check_program


def issues_for(source: str):
    ast = Parser(Lexer(source).tokenize()).parse()
    return [str(i) for i in check_program(ast)]


def test_no_issues_on_clean_code():
    src = """
    fn add(a: int, b: int) -> int { return a + b }
    let x: int = 5
    print(add(1, 2))
    """
    assert issues_for(src) == []

def test_flags_var_type_mismatch():
    issues = issues_for('let x: int = "oops"')
    assert len(issues) == 1
    assert "variable 'x'" in issues[0]

def test_flags_return_type_mismatch():
    issues = issues_for('fn f() -> int { return "no" }')
    assert any("function 'f'" in i for i in issues)

def test_flags_wrong_arg_count():
    src = "fn add(a: int, b: int) -> int { return a + b }\nadd(1)"
    issues = issues_for(src)
    assert any("expected 2" in i for i in issues)

def test_flags_wrong_arg_type():
    src = "fn add(a: int, b: int) -> int { return a + b }\nadd(1, \"x\")"
    issues = issues_for(src)
    assert any("argument 'b'" in i for i in issues)

def test_allows_int_for_float_param():
    src = "fn f(x: float) -> float { return x }\nf(3)"
    assert issues_for(src) == []

def test_allows_defaults_to_reduce_required_count():
    src = 'fn greet(name, greeting = "hi") { print(greeting) }\ngreet("x")'
    assert issues_for(src) == []

def test_does_not_flag_dynamic_calls_to_unknown_functions():
    # Builtins / not locally declared — the checker must not guess wildly.
    assert issues_for('print("hello")') == []

def test_does_not_flag_any_type_hint():
    assert issues_for('let x: any = "whatever"') == []


# ── v3.2: enum match exhaustiveness ────────────────────────────────────────

def test_flags_non_exhaustive_enum_match():
    src = """
    enum Status { Active, Inactive, Pending }
    fn label(s) {
        match s {
            case Status.Active { return "on" }
            case Status.Inactive { return "off" }
        }
    }
    """
    issues = issues_for(src)
    assert any("non-exhaustive" in i and "Pending" in i for i in issues)

def test_no_issue_when_all_variants_handled():
    src = """
    enum Status { Active, Inactive }
    fn label(s) {
        match s {
            case Status.Active { return "on" }
            case Status.Inactive { return "off" }
        }
    }
    """
    assert issues_for(src) == []

def test_no_issue_when_default_present():
    src = """
    enum Status { Active, Inactive, Pending }
    fn label(s) {
        match s {
            case Status.Active { return "on" }
            default { return "other" }
        }
    }
    """
    assert issues_for(src) == []
