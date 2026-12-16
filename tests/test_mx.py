"""
MX Language Test Suite (pytest)
Run with:  pytest -q
"""

import io
import sys
import os
import contextlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from lexer import Lexer
from parser import Parser
from interpreter import Interpreter, RuntimeError_, MXThrow


def run(source: str) -> str:
    """Run MX source, return captured stdout."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        tokens = Lexer(source).tokenize()
        ast = Parser(tokens).parse()
        Interpreter().run(ast)
    return buf.getvalue()


# ── Core language ─────────────────────────────────────────────────────────

def test_arithmetic():
    assert run("print(2 + 3 * 4)") == "14\n"
    assert run("print(10 / 3)") == "3\n"
    assert run("print(10.0 / 4)") == "2.5\n"
    assert run("print(2 ** 10)") == "1024\n"
    assert run("print(-5 % 3)") == "1\n"

def test_variables_and_consts():
    assert run("let x = 5\nx += 3\nprint(x)") == "8\n"
    out = run("const PI = 3\ntry { PI = 4 } catch (e) { print('immutable') }")
    assert "immutable" in out

def test_functions_and_recursion():
    src = """
    fn fact(n) { if n <= 1 { return 1 } return n * fact(n - 1) }
    print(fact(6))
    """
    assert run(src) == "720\n"

def test_closures():
    src = """
    fn make_counter() {
        let count = 0
        fn inc() { count += 1  return count }
        return inc
    }
    let c = make_counter()
    print(c())
    print(c())
    print(c())
    """
    assert run(src) == "1\n2\n3\n"

def test_default_params():
    src = 'fn greet(name, greeting="Hello") { print(greeting + ", " + name) }\ngreet("Manish")'
    assert run(src) == "Hello, Manish\n"


# ── Control flow ──────────────────────────────────────────────────────────

def test_if_else():
    assert run('if 1 > 0 { print("yes") } else { print("no") }') == "yes\n"

def test_while_break_continue():
    src = """
    let i = 0
    while true {
        i += 1
        if i == 3 { continue }
        if i > 5 { break }
        print(i)
    }
    """
    assert run(src) == "1\n2\n4\n5\n"

def test_for_range():
    assert run("for i in range(3) { print(i) }") == "0\n1\n2\n"

def test_ternary():
    assert run('print(5 > 3 ? "big" : "small")') == "big\n"

def test_match_stmt():
    src = 'match 2 { case 1 { print("one") } case 2 { print("two") } default { print("?") } }'
    assert run(src) == "two\n"


# ── Data structures ───────────────────────────────────────────────────────

def test_arrays():
    src = """
    let a = [1, 2, 3]
    a.push(4)
    print(a)
    print(a.length)
    print(a.contains(3))
    """
    assert run(src) == "[1, 2, 3, 4]\n4\ntrue\n"

def test_array_higher_order():
    src = """
    let a = [1, 2, 3, 4]
    print(a.map(|x| x * 2))
    print(a.filter(|x| x % 2 == 0))
    print(a.reduce(|acc, x| acc + x, 0))
    """
    assert run(src) == "[2, 4, 6, 8]\n[2, 4]\n10\n"

def test_dict_ops():
    src = """
    let m = { a: 1, b: 2 }
    print(m.get("a"))
    m.set("c", 3)
    print(m.has("c"))
    print(m.length)
    """
    assert run(src) == "1\ntrue\n3\n"

def test_ranges():
    assert run("print([0..5])") == "[0, 1, 2, 3, 4]\n"

def test_structs():
    src = """
    struct Point { x: int  y: int }
    let p = new Point { x: 1, y: 2 }
    print(p.x + p.y)
    """
    assert run(src) == "3\n"


# ── OOP ───────────────────────────────────────────────────────────────────

def test_classes_and_inheritance():
    src = """
    class Animal {
        fn init(name) { self.name = name }
        fn speak() { return self.name + " makes a sound" }
    }
    class Dog extends Animal {
        fn init(name) { super(name) }
        fn speak() { return self.name + " barks" }
    }
    let d = new Dog("Rex")
    print(d.speak())
    print(d.name)
    """
    assert run(src) == "Rex barks\nRex\n"

def test_class_field_defaults():
    src = """
    class Counter {
        let count = 0
        fn inc() { self.count += 1 }
    }
    let c = new Counter()
    c.inc(); c.inc(); c.inc()
    print(c.count)
    """
    assert run(src) == "3\n"


# ── Exceptions ────────────────────────────────────────────────────────────

def test_try_catch():
    src = 'try { throw "boom" } catch (e) { print("caught: " + e) }'
    assert run(src) == "caught: boom\n"

def test_try_finally_always_runs():
    src = """
    fn f() {
        try {
            return 1
        } finally {
            print("cleanup")
        }
    }
    print(f())
    """
    assert run(src) == "cleanup\n1\n"

def test_runtime_error_is_catchable():
    src = """
    try {
        let x = 1 / 0
    } catch (e) {
        print("caught div by zero")
    }
    """
    assert run(src) == "caught div by zero\n"


# ── Lambdas & f-strings ───────────────────────────────────────────────────

def test_lambda_expr_body():
    assert run("let sq = |x| x * x\nprint(sq(5))") == "25\n"

def test_lambda_block_body():
    src = "let f = |x| { let y = x + 1  return y * 2 }\nprint(f(3))"
    assert run(src) == "8\n"

def test_fstring():
    src = 'let name = "World"\nprint(f"Hello, {name}! {1+1}")'
    assert run(src) == "Hello, World! 2\n"


# ── Bitwise / logical ─────────────────────────────────────────────────────

def test_bitwise_ops():
    assert run("print(5 & 3)") == "1\n"
    assert run("print(5 | 2)") == "7\n"
    assert run("print(5 ^ 1)") == "4\n"
    assert run("print(1 << 4)") == "16\n"
    assert run("print(16 >> 2)") == "4\n"

def test_logical_short_circuit():
    src = """
    fn side_effect() { print("called") return true }
    if false and side_effect() { }
    if true or side_effect() { }
    """
    assert run(src) == ""


# ── Errors ────────────────────────────────────────────────────────────────

def test_undefined_variable_raises():
    try:
        run("print(undefined_var)")
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass

def test_division_by_zero_raises():
    try:
        run("print(1 / 0)")
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass


# ── v3.1: enums with associated data ───────────────────────────────────────

def test_enum_unit_variant():
    src = "enum Status { Active, Inactive }\nprint(Status.Active)"
    assert run(src) == "Status.Active\n"

def test_enum_variant_with_fields():
    src = "enum Shape { Circle(radius) }\nlet c = Shape.Circle(5)\nprint(c)"
    assert run(src) == "Shape.Circle(radius: 5)\n"

def test_enum_match_destructures_fields():
    src = """
    enum Shape { Circle(radius), Rectangle(w, h), Empty }
    fn area(s) {
        match s {
            case Shape.Circle(r) { return 3 * r * r }
            case Shape.Rectangle(w, h) { return w * h }
            case Shape.Empty { return 0 }
        }
    }
    print(area(Shape.Circle(2)))
    print(area(Shape.Rectangle(3, 4)))
    print(area(Shape.Empty))
    """
    assert run(src) == "12\n12\n0\n"

def test_enum_equality():
    src = """
    enum Color { Red, Green }
    print(Color.Red == Color.Red)
    print(Color.Red == Color.Green)
    """
    assert run(src) == "true\nfalse\n"

def test_enum_variant_wrong_arity_raises():
    src = "enum Shape { Circle(radius) }\nShape.Circle(1, 2)"
    try:
        run(src)
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass


# ── v3.1: destructuring declarations ───────────────────────────────────────

def test_array_destructure():
    assert run("let [a, b] = [1, 2]\nprint(a + b)") == "3\n"

def test_array_destructure_too_few_elements_raises():
    try:
        run("let [a, b, c] = [1, 2]")
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass

def test_dict_destructure():
    src = 'let user = { name: "Manish", age: 21 }\nlet { name, age } = user\nprint(name + " " + str(age))'
    assert run(src) == "Manish 21\n"

def test_struct_destructure():
    src = "struct Point { x: int  y: int }\nlet p = new Point { x: 3, y: 4 }\nlet { x, y } = p\nprint(x + y)"
    assert run(src) == "7\n"

def test_instance_destructure():
    src = """
    class Vec2 { fn init(x, y) { self.x = x  self.y = y } }
    let v = new Vec2(7, 8)
    let { x, y } = v
    print(x + y)
    """
    assert run(src) == "15\n"


# ── v3.2: match guards ─────────────────────────────────────────────────────

def test_match_guard_basic():
    src = """
    fn classify(n) {
        match n {
            case x if x < 0 { return "negative" }
            case 0 { return "zero" }
            case x if x % 2 == 0 { return "even" }
            default { return "odd" }
        }
    }
    print(classify(-5))
    print(classify(0))
    print(classify(4))
    print(classify(7))
    """
    assert run(src) == "negative\nzero\neven\nodd\n"

def test_match_guard_survives_optimizer():
    # Regression: the constant-folding optimizer must preserve the `guard`
    # field on MatchCase (it was silently dropped in an earlier version).
    src = 'fn f(n) { match n { case x if x > 10 { return "big" } default { return "small" } } }\nprint(f(20))\nprint(f(2))'
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        from optimizer import optimize
        ast = optimize(Parser(Lexer(src).tokenize()).parse())
        Interpreter().run(ast)
    assert buf.getvalue() == "big\nsmall\n"

def test_bare_ident_pattern_binds_subject():
    assert run("match 42 { case x { print(x) } }") == "42\n"


# ── v3.2: array/dict destructuring patterns in match ───────────────────────

def test_match_array_pattern():
    src = """
    fn describe(arr) {
        match arr {
            case [] { return "empty" }
            case [x] { return "single:" + str(x) }
            case [a, b] { return "pair" }
            case [first, ..rest] { return "first=" + str(first) + " rest=" + str(rest.length) }
        }
    }
    print(describe([]))
    print(describe([1]))
    print(describe([1, 2]))
    print(describe([1, 2, 3, 4]))
    """
    assert run(src) == "empty\nsingle:1\npair\nfirst=1 rest=3\n"

def test_match_dict_pattern():
    src = """
    fn handle(event) {
        match event {
            case { type, x, y } { return "move" }
            case { type } { return "generic:" + type }
            default { return "unknown" }
        }
    }
    print(handle({ type: "click", x: 1, y: 2 }))
    print(handle({ type: "focus" }))
    print(handle({}))
    """
    assert run(src) == "move\ngeneric:focus\nunknown\n"


# ── v3.2: enum match exhaustiveness (runtime safety net) ───────────────────

def test_enum_match_non_exhaustive_raises():
    src = """
    enum Status { Active, Inactive, Pending }
    fn label(s) {
        match s {
            case Status.Active { return "on" }
            case Status.Inactive { return "off" }
        }
    }
    label(Status.Pending)
    """
    try:
        run(src)
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass

def test_enum_match_with_default_does_not_raise():
    src = """
    enum Status { Active, Inactive, Pending }
    fn label(s) {
        match s {
            case Status.Active { return "on" }
            default { return "other" }
        }
    }
    print(label(Status.Pending))
    """
    assert run(src) == "other\n"


# ── v2.1: type enforcement (Java-style protection) ────────────────────────

def test_var_type_check_pass():
    assert run("let x: int = 5\nprint(x)") == "5\n"

def test_var_type_check_fail():
    try:
        run('let x: int = "oops"')
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass

def test_fn_param_type_check_fail():
    src = "fn add(a: int, b: int) -> int { return a + b }\nadd(1, \"x\")"
    try:
        run(src)
        assert False, "expected RuntimeError_"
    except RuntimeError_:
        pass

def test_fn_param_type_check_pass():
    src = "fn add(a: int, b: int) -> int { return a + b }\nprint(add(2, 3))"
    assert run(src) == "5\n"

def test_int_satisfies_float_hint():
    assert run("fn f(x: float) -> float { return x }\nprint(f(3))") == "3\n"


# ── v2.1: access modifiers ─────────────────────────────────────────────────

def test_private_field_blocked_externally():
    src = """
    class C { private let secret = 42 }
    let c = new C()
    try { print(c.secret) } catch (e) { print("blocked") }
    """
    assert run(src) == "blocked\n"

def test_private_field_accessible_inside_class():
    src = """
    class C {
        private let secret = 42
        fn reveal() { return self.secret }
    }
    print(new C().reveal())
    """
    assert run(src) == "42\n"

def test_public_field_default_accessible():
    src = "class C { let x = 1 }\nprint(new C().x)"
    assert run(src) == "1\n"

def test_private_method_blocked_externally():
    src = """
    class C { private fn helper() { return 1 } }
    let c = new C()
    try { c.helper() } catch (e) { print("blocked") }
    """
    assert run(src) == "blocked\n"


# ── v2.1: final classes / methods ─────────────────────────────────────────

def test_final_class_cannot_extend():
    src = """
    final class Sealed { }
    try { class Broken extends Sealed { } } catch (e) { print("blocked") }
    """
    assert run(src) == "blocked\n"

def test_final_method_cannot_override():
    src = """
    class Base { final fn greet() { return "base" } }
    try { class Derived extends Base { fn greet() { return "d" } } } catch (e) { print("blocked") }
    """
    assert run(src) == "blocked\n"


# ── v2.1: safe navigation & null-coalescing ───────────────────────────────

def test_safe_navigation_on_null():
    assert run("let x = null\nprint(x?.length)") == "null\n"

def test_null_coalescing():
    assert run('print(null ?? "fallback")') == "fallback\n"
    assert run("print(5 ?? 10)") == "5\n"


# ── v2.1: optimizer (constant folding) preserves semantics ────────────────

def test_optimizer_preserves_semantics():
    from optimizer import optimize
    src = """
    fn f(n) {
        if 2 + 2 == 4 { return n * (3 - 1) }
        return -1
    }
    print(f(5))
    """
    buf = io.StringIO()
    tokens = Lexer(src).tokenize()
    ast = Parser(tokens).parse()
    optimized_ast = optimize(ast)
    with contextlib.redirect_stdout(buf):
        Interpreter().run(optimized_ast)
    assert buf.getvalue() == "10\n"

def test_optimizer_folds_constants_into_literals():
    from optimizer import fold_expr
    from ast_nodes import BinOp, IntLit
    folded = fold_expr(BinOp(op='+', left=IntLit(value=2), right=IntLit(value=3)))
    assert isinstance(folded, IntLit) and folded.value == 5

def test_optimizer_does_not_fold_division():
    from optimizer import fold_expr
    from ast_nodes import BinOp, IntLit
    # division is intentionally excluded from folding (div-by-zero must stay a runtime error)
    folded = fold_expr(BinOp(op='/', left=IntLit(value=1), right=IntLit(value=0)))
    assert isinstance(folded, BinOp)
