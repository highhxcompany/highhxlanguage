MX Core
Language and type system

MX Native
Native compiler

MX Runtime
Memory and concurrency

MX Web
Backend applications

MX Tensor
AI and machine learning

MX Finance
Banking and trading

MX Verify
Formal verification

MX Secure
Capability-based security

MX Data
Data processing

MX Package
Dependency ecosystem

MX Studio
Developer environment

MX Bench
Performance benchmarking

9. Implementation order
   Phase Engineering objective
   1 Complete existing VM and language semantics
   2 Build native runtime in Rust or C++
   3 Implement typed SSA intermediate representation
   4 Integrate LLVM and MLIR
   5 Implement AOT compilation
   6 Implement memory management and concurrency
   7 Build MX Web
   8 Build MX Tensor
   9 Build MX Finance
   10 Add formal verification and effect system
   11 Implement adaptive JIT compilation
   12 Complete security, compatibility and production validation
10. What makes MX different?

# MX Language

<div align="center">

![MX Language](https://img.shields.io/badge/MX-Language%20v4.1-blue?style=for-the-badge)

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Interpreter](https://img.shields.io/badge/Interpreter-Tree--Walking-green?style=flat-square)
![VM](https://img.shields.io/badge/VM-Slot--Based%20Bytecode-ff69b4?style=flat-square)
![Parser](https://img.shields.io/badge/Recursive%20Descent-Parser-orange?style=flat-square)
![OOP](https://img.shields.io/badge/OOP-Classes%20%2B%20Access%20Control-purple?style=flat-square)
![Types](https://img.shields.io/badge/Types-Checked%20%2B%20Static%20Linter-blueviolet?style=flat-square)
![Tests](https://img.shields.io/badge/Tests-110%20Passing-brightgreen?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-red?style=flat-square)

**A Modern, Production-Grade Programming Language Built From Scratch**

_Classes with Java-style access control (`public`/`private`/`protected`/
`final`) · enums with associated data · destructuring · enforced type
hints · a best-effort static type checker (`mx --check`) · dictionaries ·
closures & lambdas · exceptions · pattern matching · f-strings ·
null-safety (`?.` `??`) · a compile-time constant-folding optimizer · a
bytecode compiler + VM with slot-based locals and upvalue closures
(`mx --vm`, ~2x faster on recursive/loop-heavy code, now with try/catch
support too) — all in ~4,700 lines of clean, dependency-free Python._

</div>

---

## Overview

MX is a complete interpreted programming language implemented entirely in
Python, with no external dependencies. It provides a full language
pipeline — lexer → parser → AST → tree-walking interpreter — and a
feature set closer to what you'd expect from Python or a scripting-mode
C++/Rust than a toy teaching language:

- Object-oriented programming: `class`, `extends`, `self`, `super(...)`
- **Java-style protection**: `public`/`private`/`protected` fields &
  methods (enforced at runtime, not just convention), plus `final`
  classes/methods that cannot be extended or overridden
- **Enforced type hints**: `let x: int`, `fn f(a: int) -> str` are checked
  at runtime and raise a catchable, descriptive type error on mismatch
- Null-safety: safe navigation (`obj?.attr`) and null-coalescing (`a ?? b`)
- **Enums with associated data** (`enum Shape { Circle(radius), Empty }`)
  and pattern matching that destructures variant fields
  (`case Shape.Circle(r) { ... }`)
- **Advanced `match` patterns**: guards (`case x if x > 0`), array
  destructuring (`case [a, b, ..rest]`), and dict/struct/instance
  destructuring (`case { name, age }`) — plus **exhaustiveness checking**
  for enum matches (a catchable runtime error, and a static `--check`
  warning, if a variant isn't handled and there's no `default`)
- **Destructuring declarations**: `let [a, b] = arr` and
  `let { name, age } = obj` (works on maps, structs, and class instances)
- **Best-effort static type checker** (`mx --check`): an AST pass that
  reports likely type errors — wrong arg counts, literal type mismatches
  against declared hints — without executing the program
- **Compile-time constant folding**: a small optimizer pass evaluates
  constant subexpressions once, ahead of execution (`optimizer.py`,
  `--no-optimize` to disable/compare)
- **Bytecode compiler + VM** (`compiler.py` / `vm.py`, `mx --vm`): flat
  instruction dispatch and real jump-based control flow instead of
  recursive tree-walking, plus **slot-based local variables and upvalue
  closures** — array-indexed locals instead of dict lookups, with
  CPython/Lua-style closure capture. Measured ~2x faster than the
  tree-walker on recursive workloads. Also supports `try`/`catch`, and
  (v4.1) **classes and structs** — `new`, inheritance, access control,
  and `final` all run on the VM (method _bodies_ still run via the
  tree-walker, so class-call-heavy hot loops see less speedup than pure
  algorithmic code — see SPEC.md for the honest breakdown). Falls back
  automatically (and correctly) to the full tree-walking interpreter for
  anything outside its supported subset (`match`, enums, `try`/`finally`,
  imports, and classes declared inside a function body)
- First-class functions, closures, and lambdas (`|x| x * x`)
- Dictionaries/maps alongside arrays and structs
- `try / catch / finally` and `throw` for real exception handling —
  built-in runtime errors are catchable too
- `match / case / default` pattern matching
- F-strings (`f"{name} is {n} years old"`)
- Bitwise operators, ternary expressions, compound assignment
- A small standard library: `math`, `string`, `random`, `time`, `json`, `os`
- File imports (`import "utils.mx"`) alongside built-in modules
- A pytest suite covering the whole language (43 tests)
- Packaged with `pyproject.toml` — installable via `pip install -e .`,
  giving you an `mx` command on your `PATH`

MX still combines the simplicity of Python, the structure of C, and the
readability of Rust-inspired syntax — it's just grown up since v1.0.

---

## Architecture

```text
                MX Source Code (.mx)
                        │
                        ▼
        ┌──────────────────────────────┐
        │           Lexer              │
        │  Characters → Tokens         │
        │  (numbers, strings, f-strings,
        │   operators, keywords)       │
        └──────────────┬───────────────┘
                       │
                       ▼
        ┌──────────────────────────────┐
        │           Parser             │
        │  Precedence-climbing parser  │
        │  Tokens → AST                │
        └──────────────┬───────────────┘
                       │
                       ▼
        ┌──────────────────────────────┐
        │      Abstract Syntax Tree    │
        └──────────────┬───────────────┘
                       │
                       ▼
        ┌──────────────────────────────┐
        │         Interpreter          │
        │  Scoped environments, closures,
        │  classes, exceptions, stdlib  │
        └──────────────┬───────────────┘
                       │
                       ▼
                    Output
```

---

## Project Structure

```text
mx-lang/
│
├── mx.py              — CLI entry point / REPL
├── lexer.py           — tokenizer
├── parser.py          — recursive-descent parser
├── ast_nodes.py        — AST node definitions
├── interpreter.py      — tree-walking interpreter + runtime + stdlib
├── optimizer.py         — compile-time constant-folding pass
├── compiler.py           — AST → bytecode compiler (experimental VM front-end)
├── vm.py                 — stack-based bytecode VM (experimental)
├── typechecker.py         — best-effort static type checker (mx --check)
│
├── SPEC.md            — full language specification
├── README.md
├── pyproject.toml      — packaging (pip install -e .)
│
├── examples/
│   ├── showcase.mx        — v1.0 language tour
│   ├── algorithms.mx       — sorting/search/crypto demos
│   ├── projects.mx         — word count, sorting benchmarks
│   ├── v2_showcase.mx      — classes, maps, lambdas, exceptions, match, stdlib
│   ├── v2_1_showcase.mx    — access control, final, type checks, null-safety
│   ├── v3_1_showcase.mx    — enums, destructuring
│   ├── v3_2_showcase.mx    — match guards, array/dict patterns, exhaustiveness
│   ├── v4_0_showcase.mx    — slot-based closures, upvalues, VM try/catch
│   ├── v4_1_showcase.mx    — classes & structs running on the VM
│   ├── bench_oop.mx        — OOP-heavy benchmark (method-call-bound, see docs)
│   ├── benchmark.mx        — fib + tight-loop perf benchmark
│   ├── bench_fib.mx        — isolated recursion benchmark for --vm comparison
│   ├── vm_stress.mx        — nested loops, closures, memoized recursion
│   └── typecheck_demo.mx   — intentional type errors for `mx --check`
│
└── tests/
    ├── test_mx.py          — language pytest suite (60 tests)
    ├── test_vm.py           — compiler/VM pytest suite (38 tests)
    └── test_typechecker.py  — static checker pytest suite (12 tests)
```

---

## Installation

```bash
git clone https://github.com/yourusername/mx-lang.git
cd mx-lang
pip install -e .        # installs the `mx` command
```

Requires **Python 3.10+**, no external dependencies for the language
itself (`pytest` is only needed to run the test suite).

---

## Quick Start

```bash
mx                              # Start REPL
mx examples/v2_1_showcase.mx    # Run a file
mx -c "print(10 + 20)"          # Inline execution
mx --ast script.mx              # Debug: print the parsed AST
mx --tokens script.mx           # Debug: print the token stream
mx --no-optimize script.mx      # Disable constant-folding optimizer
mx --vm examples/bench_fib.mx   # Run via the experimental bytecode VM
mx --check script.mx            # Best-effort static type check
```

```text
mx> let name = "Manish"
mx> print(f"Hello, {name}!")
Hello, Manish!
```

---

## Language Tour

### Variables & Types

```mx
let age = 21
let name: str = "Manish"
const PI = 3.14159
```

### Functions, Defaults, Recursion, Closures

```mx
fn add(a: int, b: int) -> int { return a + b }

fn greet(name, message = "Hello") {
    print(message + ", " + name)
}

fn factorial(n) {
    if n <= 1 { return 1 }
    return n * factorial(n - 1)
}

fn make_counter() {
    let count = 0
    fn inc() { count += 1  return count }
    return inc
}
let counter = make_counter()
print(counter())   // 1
print(counter())   // 2
```

### Lambdas & Higher-Order Functions

```mx
let square = |x| x * x
let nums = [1, 2, 3, 4, 5]
print(nums.map(|x| x * x))          // [1, 4, 9, 16, 25]
print(nums.filter(|x| x % 2 == 0))  // [2, 4]
print(nums.reduce(|acc, x| acc + x, 0))  // 15
```

### Control Flow & Ternary

```mx
if age >= 18 { print("Adult") } else { print("Minor") }

while i < 5 { i += 1 }

for i in range(10) { print(i) }

let label = score > 50 ? "pass" : "fail"
```

### Pattern Matching

```mx
match status {
    case 200 { print("OK") }
    case 404 { print("Not Found") }
    default  { print("Unknown") }
}
```

### Arrays & Maps

```mx
let nums = [1, 2, 3]
nums.push(4)
print(nums.length)

let user = { name: "Manish", age: 21 }
print(user.get("name"))
user.set("city", "Hyderabad")
```

### Structs & Classes

```mx
struct Point { x: int  y: int }
let p = new Point { x: 10, y: 20 }

class Animal {
    let name = "unknown"
    fn init(name) { self.name = name }
    fn speak() { print(self.name + " makes a sound") }
}

class Dog extends Animal {
    fn init(name) { super(name) }
    fn speak() { print(self.name + " barks") }
}

let d = new Dog("Rex")
d.speak()   // Rex barks
```

### Access Control, `final`, and Enforced Types (Java-style protection)

```mx
class BankAccount {
    private let balance = 0
    public let owner = "unknown"

    private fn audit(msg) { print("[audit] " + msg) }

    public fn deposit(amount: float) {
        self.audit("deposit " + str(amount))
        self.balance += amount
    }
}

let acc = new BankAccount()
acc.deposit(100)      // ok — public
acc.balance           // [Runtime Error] Field 'balance' is private ...

final class Sealed { }
class Broken extends Sealed { }   // [Runtime Error] Cannot extend final class

fn add(a: int, b: int) -> int { return a + b }
add(1, "x")   // [Runtime Error] Type mismatch in argument 'b' of 'add': ...
```

All of these raise normal, catchable MX exceptions — wrap in `try/catch`
if you want to handle them instead of failing fast.

### Null-Safety

```mx
let profile = null
print(profile?.bio)             // null, no crash
let timeout = config?.timeout ?? 30
```

### Enums (with associated data) & Destructuring

```mx
enum Shape {
    Circle(radius),
    Rectangle(width, height),
    Empty
}

fn area(s) {
    match s {
        case Shape.Circle(r) { return 3.14159 * r * r }
        case Shape.Rectangle(w, h) { return w * h }
        case Shape.Empty { return 0 }
    }
}
print(area(Shape.Circle(5)))

let [a, b] = [1, 2]
let { name, age } = { name: "Manish", age: 21 }
print(a + b)
print(f"{name} is {age}")
```

### Match Guards & Destructuring Patterns

```mx
fn classify(n) {
    match n {
        case x if x < 0 { return "negative" }   // `x` binds, then is checked
        case 0 { return "zero" }
        case [a, b] { return "pair" }            // array pattern
        case { name } { return "has a name" }    // dict/struct/instance pattern
        default { return "other" }
    }
}
```

If a `match` on an enum value has no `default` and misses a variant, MX
raises a clear runtime error instead of silently doing nothing — and
`mx --check` catches the same gap statically, before you even run it.

### Static Type Checker (read-only, doesn't execute)

```bash
mx --check script.mx
```

```
3 potential issue(s) found:
  - variable 'x' declared as 'int' but assigned a literal of type 'str'
  - 'add' called with 1 argument(s), expected 2
  - argument 'b' of 'add' expects 'int' but got a literal of type 'str'
```

### Bytecode VM (opt-in, slot-based locals, classes)

```bash
mx --vm examples/bench_fib.mx     # runs on the bytecode VM
mx examples/bench_fib.mx          # tree-walking interpreter (default)
```

```mx
fn make_fns() {
    let fns = []
    for i in range(3) { fns.push(|| i * 10) }   // upvalue closures
    return fns
}
print(make_fns()[1]())   // 10 — each iteration captured its own `i`

class Validator {
    fn check(n) {
        if n < 0 { throw "negative" }
        return n
    }
}
fn safe_check(v, n) {
    try { return v.check(n) } catch (e) { return -1 }   // VM: try/catch + classes
}
print(safe_check(new Validator(), -5))
```

Both backends produce identical output. `--vm` is measurably faster for
recursion/loop-heavy code because function-local variables resolve to
array slots at compile time (not dict lookups), closures capture them via
upvalues (CPython/Lua-style), and control flow compiles to real jump
instructions instead of Python exceptions. Classes, `new`, inheritance,
and access control now compile and run on the VM too (v4.1) — but method
_bodies_ still execute via the tree-walker either way (they need a real
closure `Env` for `self`/`super` that VM function frames don't have), so
a hot loop dominated by method calls won't see much net speedup from
`--vm` — the win is in the surrounding control flow, not method dispatch.
Programs using `match`, enums, `import`, `try`/`finally`, or a class
declared inside a function body automatically fall back to the
tree-walking interpreter with a one-line notice — nothing
ever fails to run.

### Exceptions

```mx
fn safe_divide(a, b) {
    try {
        if b == 0 { throw "division by zero" }
        return a / b
    } catch (e) {
        print("caught: " + e)
        return null
    } finally {
        print("cleanup runs no matter what")
    }
}
```

### F-Strings & Standard Library

```mx
let name = "Manish"
print(f"Hello, {name}! {1 + 1}")

import json
let payload = json.stringify({ ok: true, value: 42 })
print(payload)

import random
print(random.randint(1, 6))
```

---

## Built-in Functions

| Function                                                              | Description                     |
| --------------------------------------------------------------------- | ------------------------------- |
| `print()` `input()`                                                   | I/O                             |
| `len()` `type()`                                                      | Introspection                   |
| `int()` `float()` `str()` `bool()`                                    | Conversion                      |
| `range()` `dict()` `array()`                                          | Construction                    |
| `push()` `pop()` `append()` `contains()` `keys()`                     | Collections                     |
| `sqrt()` `abs()` `max()` `min()` `floor()` `ceil()` `round()` `sum()` | Math                            |
| `assert()`                                                            | Lightweight in-language testing |
| `json_stringify()` `json_parse()`                                     | JSON                            |
| `read_file()` `write_file()` `file_exists()`                          | File I/O                        |
| `exit()`                                                              | Process control                 |

Standard modules: `math`, `string`, `random`, `time`, `json`, `os` —
imported with `import math`, used flat (`sqrt(2)`) or namespaced
(`math.sqrt(2)`).

---

## Error Handling

MX gives detailed, compiler-style diagnostics, and most runtime errors
are catchable from MX code itself via `try/catch`:

```text
[Lexer Error]   Line 3, Col 8:  Unexpected character '@'
[Parse Error]   Line 12, Col 4: Expected '}'
[Runtime Error] Division by zero
```

```mx
try {
    let x = 1 / 0
} catch (e) {
    print("caught: " + e)
}
```

---

## Testing

```bash
pip install pytest
pytest -q
```

The suite in `tests/test_mx.py` exercises arithmetic, closures, control
flow, arrays, maps, structs, classes/inheritance, exceptions, lambdas,
f-strings, bitwise operators, runtime type enforcement, access control,
`final`, null-safety, enums, destructuring, match guards/patterns/
exhaustiveness, and the constant-folding optimizer. `tests/test_vm.py`
adds parity checks between the tree-walking interpreter and the bytecode
VM, fallback and nested-loop scope regression tests, coverage for
slot/upvalue closures, variable shadowing, const-locals, try/catch
interacting with loops, and (v4.1) classes/structs/inheritance/access-
control running on the VM. `tests/test_typechecker.py` covers the static
checker, including exhaustiveness. 110 tests total, all passing.

---

## Why MX?

Building (and now hardening) a programming language is one of the
highest-leverage exercises in software engineering. MX v2.0 exists to
explore, end-to-end:

- Lexing, precedence-climbing parsing, and AST design
- Scope resolution, closures, and environment chains
- Object models: single inheritance, method resolution order, `super`
- Exception propagation and `finally` semantics
- Standard library design and module systems
- Testing and packaging a language implementation like a real project

---

## Roadmap (v5.0)

- Widen the VM's supported subset to `match`, enums, and `try`/`finally`
  (the latter needs a pending-action mechanism to stay correct)
- Compile method bodies themselves to bytecode — right now they always
  run via the tree-walker even when called from VM-compiled code, which
  is why class-heavy hot loops don't fully benefit from `--vm` yet
- Full whole-program type inference (beyond the current literal-level
  static checker)
- Generics & structural interfaces
- Package manager & module registry
- VS Code extension / Language Server Protocol
- Dead-code elimination beyond constant `if` branches

**Deliberately deferred, not forgotten:** async/coroutines, full
generics, and `mut`/immutability-by-default are each substantial design
decisions (immutability-by-default in particular would change the
semantics of every existing MX program) — better to design them properly
than bolt them on. A formatter, linter, and full LSP are real, multi-week
tooling projects in their own right rather than language features; they
belong as separate efforts once the core language stabilizes further.

---

## Contributing

Ideas welcome: new built-ins, additional stdlib modules, a bytecode VM,
better error messages, tooling. See `SPEC.md` for the full grammar.

---

## Author

### Manish Nalumachu

Computer Science Engineer
AI • Systems Programming • Language Design • Machine Learning • Compiler Construction

---

<div align="center">

### Build Languages. Understand Systems. Master Computing.

⭐ Star the repository if you found MX Language interesting.

</div>
