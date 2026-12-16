"""
Tests for the experimental bytecode compiler + VM (compiler.py / vm.py).
"""

import io
import sys
import os
import contextlib
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from lexer import Lexer
from parser import Parser
from interpreter import Interpreter, RuntimeError_
from optimizer import optimize
from compiler import compile_program, Unsupported
from vm import VM


def run_tree(source: str) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ast = optimize(Parser(Lexer(source).tokenize()).parse())
        Interpreter().run(ast)
    return buf.getvalue()


def run_vm(source: str) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ast = optimize(Parser(Lexer(source).tokenize()).parse())
        interp = Interpreter()
        chunk = compile_program(ast)
        VM(interp).run(chunk, interp.globals)
    return buf.getvalue()


def assert_parity(source: str):
    """Assert the VM and tree-walking interpreter produce identical output."""
    tree_out = run_tree(source)
    vm_out = run_vm(source)
    assert tree_out == vm_out, f"tree={tree_out!r} vm={vm_out!r}"
    return tree_out


# ── Core arithmetic / control flow ────────────────────────────────────────

def test_vm_arithmetic():
    assert assert_parity("print(2 + 3 * 4)\nprint(10 / 3)\nprint(2 ** 8)") == "14\n3\n256\n"

def test_vm_if_else():
    assert assert_parity('if 5 > 3 { print("yes") } else { print("no") }') == "yes\n"

def test_vm_while_break_continue():
    src = """
    let i = 0
    while true {
        i += 1
        if i == 3 { continue }
        if i > 5 { break }
        print(i)
    }
    """
    assert assert_parity(src) == "1\n2\n4\n5\n"

def test_vm_for_range():
    assert assert_parity("for i in range(4) { print(i) }") == "0\n1\n2\n3\n"

def test_vm_ternary():
    assert assert_parity('print(5 > 3 ? "big" : "small")') == "big\n"

def test_vm_bitwise():
    assert assert_parity("print(5 & 3)\nprint(5 | 2)\nprint(1 << 4)") == "1\n7\n16\n"


# ── Functions / recursion / closures ──────────────────────────────────────

def test_vm_recursion():
    src = "fn fact(n) { if n <= 1 { return 1 } return n * fact(n - 1) }\nprint(fact(7))"
    assert assert_parity(src) == "5040\n"

def test_vm_closures():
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
    assert assert_parity(src) == "1\n2\n3\n"

def test_vm_default_params():
    src = 'fn greet(name, greeting = "Hi") { print(greeting + ", " + name) }\ngreet("Manish")'
    assert assert_parity(src) == "Hi, Manish\n"

def test_vm_lambda():
    assert assert_parity("let sq = |x| x * x\nprint(sq(6))") == "36\n"


# ── Data structures ────────────────────────────────────────────────────────

def test_vm_arrays():
    src = "let a = [1, 2, 3]\nprint(a[0] + a[2])\nprint(a.length)"
    assert assert_parity(src) == "4\n3\n"

def test_vm_array_higher_order():
    src = """
    let a = [1, 2, 3, 4]
    print(a.map(|x| x * 2))
    print(a.filter(|x| x % 2 == 0))
    """
    assert assert_parity(src) == "[2, 4, 6, 8]\n[2, 4]\n"

def test_vm_dict():
    src = 'let m = { a: 1, b: 2 }\nprint(m.get("a"))\nm.set("c", 3)\nprint(m.length)'
    assert assert_parity(src) == "1\n3\n"

def test_vm_fstring():
    src = 'let name = "World"\nprint(f"Hello, {name}! {1+1}")'
    assert assert_parity(src) == "Hello, World! 2\n"

def test_vm_index_assign():
    src = "let a = [1, 2, 3]\na[1] = 99\nprint(a)"
    assert assert_parity(src) == "[1, 99, 3]\n"

def test_vm_null_coalescing():
    assert assert_parity('print(null ?? "fallback")\nprint(5 ?? 10)') == "fallback\n5\n"


# ── Regression: break/continue must unwind per-iteration scopes correctly ─

def test_vm_nested_for_break_continue_scope_integrity():
    src = """
    let pairs = []
    for i in range(5) {
        for j in range(5) {
            if j > i { break }
            if (i + j) % 2 == 0 { continue }
            pairs.push([i, j])
        }
    }
    print(pairs.length)
    """
    assert assert_parity(src) == "6\n"

def test_vm_break_in_nested_if_inside_while():
    src = """
    let i = 0
    let count = 0
    while true {
        i += 1
        if i > 10 {
            if true { break }
        }
        count += 1
    }
    print(count)
    print(i)
    """
    assert assert_parity(src) == "10\n11\n"

def test_vm_for_loop_variable_isolated_per_iteration():
    # Each iteration's loop variable must be a fresh binding — closures
    # created inside the loop should capture the value at that iteration.
    src = """
    let fns = []
    for i in range(3) {
        fns.push(|| i)
    }
    print(fns[0]())
    print(fns[1]())
    print(fns[2]())
    """
    assert assert_parity(src) == "0\n1\n2\n"

def test_vm_break_from_outer_for_leaves_env_stack_balanced():
    # After the whole nested-loop construct finishes, code outside it must
    # see the correct (unshadowed) global 'x'.
    src = """
    let x = "outer"
    for i in range(3) {
        let x = "inner"
        for j in range(3) {
            if j == 1 { break }
        }
    }
    print(x)
    """
    assert assert_parity(src) == "outer\n"


# ── Fallback behavior for unsupported constructs ──────────────────────────

def test_vm_supports_classes_and_inheritance():
    # v4.1: the VM now compiles class declarations, `new`, and instance
    # member access/calls directly (methods still run via the tree-walker,
    # since method bodies are never VM-compiled — only the surrounding
    # declaration/instantiation/call machinery is).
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
    assert assert_parity(src) == "Rex barks\nRex\n"

def test_vm_class_access_control_enforced():
    src = """
    class C {
        private let secret = 42
        fn reveal() { return self.secret }
    }
    let c = new C()
    print(c.reveal())
    try { print(c.secret) } catch (e) { print("blocked") }
    """
    assert assert_parity(src) == "42\nblocked\n"

def test_vm_class_inside_function_falls_back():
    # Deliberately out of scope: a class's methods need a real closure Env,
    # which VM function frames don't have.
    src = 'fn make() { class Local { fn x() { return 1 } } return new Local() }\nprint(make().x())'
    ast = optimize(Parser(Lexer(src).tokenize()).parse())
    with pytest.raises(Unsupported):
        compile_program(ast)
    assert run_tree(src) == "1\n"

def test_vm_supports_structs():
    src = 'struct Point { x: int  y: int }\nlet p = new Point { x: 1, y: 2 }\nprint(p.x + p.y)'
    assert assert_parity(src) == "3\n"

def test_vm_new_instance_inside_vm_function():
    # The class itself must be declared at module level, but constructing
    # and using instances *inside* a VM-compiled function works fine.
    src = """
    class Point {
        fn init(x, y) { self.x = x  self.y = y }
        fn sum() { return self.x + self.y }
    }
    fn make_point(x, y) { return new Point(x, y) }
    fn total(x, y) { return make_point(x, y).sum() }
    print(total(3, 4))
    """
    assert assert_parity(src) == "7\n"

def test_vm_supports_plain_try_catch():
    # v4.0: plain try/catch (no finally) now compiles and runs on the VM.
    src = 'try { throw "boom" } catch (e) { print(e) }'
    assert assert_parity(src) == "boom\n"

def test_vm_falls_back_for_try_finally():
    # try/finally (or try/catch/finally) still falls back — see
    # compiler.py's _compile_try docstring for why.
    src = 'try { throw "boom" } catch (e) { print(e) } finally { print("cleanup") }'
    ast = optimize(Parser(Lexer(src).tokenize()).parse())
    with pytest.raises(Unsupported):
        compile_program(ast)
    assert run_tree(src) == "boom\ncleanup\n"


# ── Interop: VM-compiled lambda passed into interpreter-side call ─────────

def test_vm_lambda_interop_with_tree_interpreter():
    """A VMFunction produced by the VM should be callable via the ordinary
    Interpreter._call path too (duck-typed dispatch)."""
    from vm import VMFunction
    src = "fn double(x) { return x * 2 }"
    ast = optimize(Parser(Lexer(src).tokenize()).parse())
    interp = Interpreter()
    chunk = compile_program(ast)
    VM(interp).run(chunk, interp.globals)
    fn = interp.globals.get('double')
    assert isinstance(fn, VMFunction)
    assert interp._call(fn, [21]) == 42


# ── v4.0: slot-based locals / upvalue closures ────────────────────────────

def test_vm_deep_closure_nesting():
    src = """
    fn outer() {
        let a = 1
        fn middle() {
            let b = 2
            fn inner() {
                let c = 3
                return a + b + c
            }
            return inner()
        }
        return middle()
    }
    print(outer())
    """
    assert assert_parity(src) == "6\n"

def test_vm_shared_mutable_upvalue():
    src = """
    fn make_pair() {
        let count = 0
        fn inc() { count += 1  return count }
        fn get() { return count }
        return [inc, get]
    }
    let pair = make_pair()
    let inc = pair[0]
    let get = pair[1]
    inc(); inc(); inc()
    print(get())
    """
    assert assert_parity(src) == "3\n"

def test_vm_function_local_for_loop_closure_isolation():
    src = """
    fn make_fns() {
        let fns = []
        for i in range(3) {
            fns.push(|| i * 10)
        }
        return fns
    }
    let fns = make_fns()
    print(fns[0]())
    print(fns[1]())
    print(fns[2]())
    """
    assert assert_parity(src) == "0\n10\n20\n"

def test_vm_module_level_for_loop_closure_isolation():
    # Regression: module-level (non-function-nested) closures over a
    # top-level for-loop variable must still isolate per iteration —
    # this exercises the closure_env fallback path, not upvalues.
    src = """
    let fns = []
    for i in range(3) {
        fns.push(|| i)
    }
    print(fns[0]())
    print(fns[1]())
    print(fns[2]())
    """
    assert assert_parity(src) == "0\n1\n2\n"

def test_vm_shadowing_distinct_slots():
    src = """
    fn f() {
        let x = 1
        if true {
            let x = 2
            if true {
                let x = 3
                print(x)
            }
            print(x)
        }
        print(x)
    }
    f()
    """
    assert assert_parity(src) == "3\n2\n1\n"

def test_vm_const_local_reassignment_blocked():
    src = """
    fn f() {
        const x = 10
        try {
            x = 20
        } catch (e) {
            return "blocked"
        }
        return "not blocked"
    }
    print(f())
    """
    assert assert_parity(src) == "blocked\n"

def test_vm_try_catch_inside_loop_with_break_continue():
    src = """
    fn risky() {
        let results = []
        for i in range(5) {
            try {
                if i == 2 { throw "skip" }
                if i == 4 { break }
                results.push(i)
            } catch (e) {
                continue
            }
        }
        return results
    }
    print(risky())
    """
    assert assert_parity(src) == "[0, 1, 3]\n"

def test_vm_try_catch_inside_while_with_break():
    src = """
    fn count_until(limit) {
        let i = 0
        while true {
            try {
                i += 1
                if i > limit { throw "done" }
            } catch (e) {
                break
            }
        }
        return i
    }
    print(count_until(7))
    """
    assert assert_parity(src) == "8\n"

def test_vm_default_param_referencing_earlier_param():
    src = "fn f(a, b = a + 1) { return b }\nprint(f(10))"
    assert assert_parity(src) == "11\n"

def test_vm_recursive_default_params():
    src = "fn power(base, exp = 2) { if exp == 0 { return 1 } return base * power(base, exp - 1) }\nprint(power(3))\nprint(power(2, 5))"
    assert assert_parity(src) == "9\n32\n"
