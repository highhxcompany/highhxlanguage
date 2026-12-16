# MX Language — Official Specification v4.1

MX is a dynamically-typed (with enforced type hints), expression-oriented
interpreted programming language. It combines Python's readability, C's
block structure, and Rust-inspired `fn`/`let`/`->` syntax, with a modern
feature set: classes with Java-style access control, dictionaries,
closures, lambdas, exception handling, pattern matching (with guards,
array/dict destructuring patterns, enum variant destructuring, and
exhaustiveness checking), enums with associated data, destructuring
declarations, f-strings, null-safety operators, a compile-time
constant-folding optimizer, a bytecode compiler + VM with slot-based
locals and upvalue closures, a best-effort static type checker, and a
small standard library.

---

## File Extension

`.mx`

---

## Running MX Programs

```bash
mx                        # Start the REPL
mx script.mx              # Run a file
mx -c "print(1 + 2)"      # Inline execution
mx --tokens script.mx     # Print the token stream (debugging)
mx --ast script.mx        # Print the parsed AST (debugging)
mx --no-optimize script.mx # Disable the constant-folding optimizer pass
mx --vm script.mx         # Run via the experimental bytecode VM
mx --check script.mx      # Best-effort static type check (doesn't execute)
mx --version              # Print version
```

If installed as a package (`pip install -e .`), `mx` is available directly
on your `PATH`. Otherwise use `python3 mx.py ...`.

---

## Types

| Type      | Example                              |
|-----------|---------------------------------------|
| `int`     | `42`, `-7`                            |
| `float`   | `3.14`, `-0.5`, `1e-3`                |
| `str`     | `"hello"`, `'world'`, `f"hi {name}"`  |
| `bool`    | `true`, `false`                       |
| `null`    | `null`                                |
| `array`   | `[1, 2, 3]`                           |
| `map`     | `{ a: 1, b: 2 }`                      |
| `struct`  | `new Point { x: 1, y: 2 }`            |
| class     | `new Dog("Rex")`                      |
| `fn`      | named functions, closures, lambdas    |
| `module`  | `import math` → `math.sqrt(2)`        |

---

## Variables

```mx
let x = 10
let name: str = "Manish"
const MAX_RETRIES = 5
```

`let` bindings are mutable; `const` bindings raise a runtime error on
reassignment.

---

## Operators

| Category   | Operators                              |
|------------|------------------------------------------|
| Arithmetic | `+ - * / % **`                         |
| Compare    | `== != < > <= >=`                      |
| Logical    | `and or not` / `&& \|\| !`             |
| Bitwise    | `& \| ^ ~ << >>`                       |
| Assignment | `= += -= *= /= %=`                     |
| Ternary    | `cond ? a : b`                         |
| Range      | `a..b` (used in arrays / for-loops)    |

Precedence (low → high): assignment, ternary, `or`/`??`, `and`, `\|`, `^`, `&`,
`not`, equality, comparison, shift, additive, multiplicative, `**`, unary,
postfix (call / index / member / `?.`).

---

## Type Enforcement (Java-style protection)

Declared type hints are checked at runtime, not just documentation:

```mx
let x: int = 5          // ok
let y: int = "oops"     // [Runtime Error] Type mismatch in variable 'y': ...

fn add(a: int, b: int) -> int { return a + b }
add(1, 2)        // ok
add(1, "x")      // [Runtime Error] Type mismatch in argument 'b' of 'add': ...
```

- `int` accepts only non-bool integers; `float` also accepts `int` (widening,
  like passing an `int` where Java expects a `double`); `str`/`bool` require
  an exact match.
- Struct/class type hints check nominal type (`p: Point`) including the
  inheritance chain for classes.
- `any` (or omitting the hint) skips checking entirely.
- These checks raise a normal, catchable runtime error — wrap risky calls
  in `try/catch` exactly like any other MX exception.

---

## Access Control: `public` / `private` / `protected`

Class fields and methods default to `public`. Mark them otherwise for
real, enforced encapsulation (not just convention):

```mx
class BankAccount {
    private let balance = 0
    public let owner = "unknown"

    private fn audit(msg) { print("[audit] " + msg) }

    public fn deposit(amount) {
        self.audit("deposit " + str(amount))
        self.balance += amount
    }
}

let acc = new BankAccount()
acc.deposit(100)     // ok — public method
acc.balance          // [Runtime Error] Field 'balance' is private ...
acc.audit("x")       // [Runtime Error] Method 'audit' is private ...
```

- `private` — accessible only from within methods of the exact declaring
  class.
- `protected` — accessible from the declaring class and any subclass in
  its inheritance chain.
- `public` (default) — accessible from anywhere.

## `final` — Sealing Classes & Methods

```mx
final class ImmutableConfig { }
class Broken extends ImmutableConfig { }   // [Runtime Error] Cannot extend final class

class Shape {
    final fn kind() { return "shape" }
}
class Circle extends Shape {
    fn kind() { return "circle" }          // [Runtime Error] Cannot override final method
}
```

---

## Null-Safety

```mx
let profile = null
print(profile?.bio)          // null, instead of a crash
let timeout = config?.timeout ?? 30   // safe navigation + fallback default
```

- `obj?.attr` (safe navigation) short-circuits to `null` if `obj` is `null`,
  instead of raising.
- `a ?? b` (null-coalescing) evaluates to `a` unless `a` is `null`, in which
  case it evaluates (and returns) `b`. Short-circuits like `and`/`or`.

---

## Functions & Closures

```mx
fn add(a: int, b: int) -> int {
    return a + b
}

fn greet(name, greeting = "Hello") {
    print(greeting + ", " + name)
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

## Lambdas

```mx
let square = |x| x * x
let add = |a, b| { return a + b }
let numbers = [1, 2, 3, 4]
print(numbers.map(|x| x * x))
print(numbers.filter(|x| x % 2 == 0))
print(numbers.reduce(|acc, x| acc + x, 0))
```

---

## Control Flow

```mx
if age >= 18 { print("adult") } else { print("minor") }

while i < 5 { i += 1 }

for i in range(10) { print(i) }
for item in [1, 2, 3] { print(item) }

let label = score > 50 ? "pass" : "fail"

match status {
    case 200 { print("ok") }
    case 404 { print("not found") }
    default  { print("unknown") }
}
```

`match` also supports guards (`case x if <cond>`), array/dict destructuring
patterns, and enum variant patterns — see the **Enums** section below,
and the "Match Patterns" subsection there for the full grammar.

---

## Arrays

```mx
let nums = [1, 2, 3]
nums.push(4)
nums.pop()
nums.reverse()
print(nums.length)
print(nums.contains(2))
print(nums.map(|x| x * 2))
print(nums.filter(|x| x > 1))
print(nums.reduce(|a, b| a + b, 0))
nums.sort()
```

Array methods: `push pop reverse join slice contains first last clone
insert remove_at index_of sum map filter reduce for_each find sort`.

## Maps / Dictionaries

```mx
let user = { name: "Manish", age: 21 }
print(user.get("name"))
user.set("city", "Hyderabad")
print(user.has("city"))
for key in user.keys() { print(key) }
```

Map methods: `get set has remove keys values items merge clone length`.

---

## Structs (plain data)

```mx
struct Point { x: int  y: int }
let p = new Point { x: 10, y: 20 }
print(p.x, p.y)
```

## Classes (OOP with inheritance)

```mx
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
d.speak()
```

- `init` is the constructor, called automatically by `new ClassName(args)`.
- `self` refers to the current instance inside methods.
- `super(args)` calls the superclass's `init`.
- Fields declared with `let` at class scope become instance defaults.
- Method lookup walks the inheritance chain at call time.
- Fields and methods may be prefixed with `public` (default), `private`,
  or `protected` for enforced access control — see below.
- A class or method may be prefixed with `final` to prevent it being
  extended/overridden — see below.

---

## Enums (with associated data)

```mx
enum Shape {
    Circle(radius),
    Rectangle(width, height),
    Empty
}

let c = Shape.Circle(5)        // variants with fields need a call
let e = Shape.Empty            // unit variants don't

fn area(s) {
    match s {
        case Shape.Circle(r) { return 3.14159 * r * r }
        case Shape.Rectangle(w, h) { return w * h }
        case Shape.Empty { return 0 }
    }
}
print(area(c))
```

- Variants with declared fields must be constructed with `()`; unit
  variants (no fields) are values directly, no call needed.
- `match` can destructure a variant's fields into new bindings:
  `case Shape.Circle(r) { ... }` binds `r` to the enum value's `radius`
  field for the body of that case.
- Enum values compare structurally with `==` (same enum, same variant,
  same field values).

### Match Patterns (guards, destructuring, exhaustiveness)

```mx
fn classify(n) {
    match n {
        case x if x < 0 { return "negative" }   // guard — x binds, then checked
        case 0 { return "zero" }
        case x if x % 2 == 0 { return "even" }
        default { return "odd" }
    }
}

fn describe(arr) {
    match arr {
        case [] { return "empty" }
        case [x] { return "single: " + str(x) }
        case [a, b] { return "pair" }
        case [first, ..rest] { return "first=" + str(first) }   // rest capture
    }
}

fn handle(event) {
    match event {
        case { type, x, y } { return "move" }   // binds by key/field name
        case { type } { return "generic: " + type }
        default { return "unknown" }
    }
}
```

- **Guards**: `case pattern if <expr>` — the pattern must match *and* the
  guard must be truthy for the case to run; otherwise matching continues
  to the next case.
- **A bare identifier pattern is a capturing binding**, not a value
  comparison: `case x { ... }` always matches and binds the subject to
  `x`. This is what makes `case x if x < 0` work. Use a literal
  (`case 0`), an enum pattern, or an array/dict pattern for anything that
  needs to actually discriminate on the subject.
- **Array patterns**: `[a, b]` matches an array of exactly that length;
  `[first, ..rest]` matches arrays of at least that many elements and
  binds the remainder as a new array.
- **Dict patterns**: `{name, age}` matches maps, structs, or class
  instances that contain *all* of those keys/fields, binding each.
- **Exhaustiveness**: if a `match` on an enum value has no `default` and
  no case handles the subject's actual variant, MX raises a catchable
  runtime error (`Non-exhaustive match: ...`) rather than silently doing
  nothing. `mx --check` also flags this statically, listing the missing
  variant(s), without needing to run the code. Non-enum matches (plain
  literals) are unaffected — they still no-op if nothing matches, since
  their possible values aren't a closed set to check exhaustively.

---

## Destructuring Declarations

```mx
let [a, b] = [1, 2]                 // array destructuring
let { name, age } = user            // map/struct/instance field destructuring

fn min_max(arr) {
    // ...
    return [lo, hi]
}
let [lo, hi] = min_max(nums)
```

- Array destructuring requires at least as many elements as bound names,
  or raises a runtime error.
- Object destructuring works on maps (by key), structs (by field), and
  class instances (by field) — any missing key/field binds to `null`.
- Both forms support `const` in place of `let`.

---

## Exception Handling

```mx
fn safe_divide(a, b) {
    try {
        if b == 0 { throw "division by zero" }
        return a / b
    } catch (e) {
        print("caught: " + e)
        return null
    } finally {
        print("cleanup always runs")
    }
}
```

- `throw expr` raises any MX value (string, struct, map, etc.) as an exception.
- Built-in runtime errors (division by zero, undefined variable, wrong
  argument count, out-of-bounds index, etc.) are also catchable — the
  `catch` variable receives the error message as a string.
- `finally` always executes, even across `return`/`break`/`continue`.

---

## F-Strings

```mx
let name = "Manish"
let n = 21
print(f"{name} is {n} years old, next year {n + 1}")
```

Use `{{` / `}}` to emit a literal brace.

---

## Modules & Imports

```mx
import math       // sqrt, sin, cos, tan, log, pow, floor, ceil, gcd, factorial, PI, E
import string      // to_upper, to_lower, join, format
import random      // random, randint, choice, shuffle, seed
import time        // now, sleep, clock
import json        // stringify, parse
import os          // file_exists, list_dir, getenv, cwd

import "utils.mx"  // local file import (relative to the running script)
```

Built-in modules expose their members both flattened into scope
(`sqrt(2)`) and under a namespace object (`math.sqrt(2)`) — use whichever
reads better.

---

## Built-in Functions

`print input len type int float str bool range push pop append contains
keys sqrt abs max min floor ceil round sum assert dict array
json_stringify json_parse read_file write_file file_exists exit`

`assert(cond, msg)` throws a catchable exception if `cond` is falsy —
useful for lightweight in-language tests.

---

## Error Diagnostics

MX reports precise, compiler-style diagnostics with line/column info:

```
[Lexer Error]   Line 3, Col 8:  Unexpected character '@'
[Parse Error]   Line 12, Col 4: Expected '}'
[Runtime Error] Division by zero
[Uncaught Exception] <thrown value>
```

---

## Architecture

```
Source (.mx)
    │
    ▼
  Lexer          tokenizes source → Token stream
    │
    ▼
  Parser         recursive-descent / precedence-climbing → AST
    │
    ▼
  Interpreter    tree-walking evaluator with scoped environments,
                 closures, classes, exceptions, and a small stdlib
    │
    ▼
  Output
```

---

## Static Type Checker (best-effort, experimental)

`mx --check script.mx` runs `typechecker.py`: an AST pass that reports
likely type errors *without executing the program*. It is deliberately
narrow — MX has no full type-inference engine — so it only flags what it
can prove from literals and declared type hints:

```bash
mx --check script.mx
```

```
3 potential issue(s) found:

  - variable 'x' declared as 'int' but assigned a literal of type 'str'  (in <module>)
  - 'add' called with 1 argument(s), expected 2  (in <module>)
  - argument 'b' of 'add' expects 'int' but got a literal of type 'str'  (in <module>)
```

It catches: type-hint mismatches on `let`/`const` literals, wrong
positional argument counts for locally-declared functions, literal
argument/return type mismatches against declared hints, and
**non-exhaustive `match` on enum values** (missing variants, no
`default`). It intentionally does **not** attempt full inference over
arbitrary expressions, generics, or class/`self` fields — when it can't
prove something is wrong, it says nothing rather than risk false
positives. An empty report means "no issues found by this pass," not a
formal type-correctness guarantee.

---

## Performance

### Compile-Time Constant Folding

Before execution, MX runs an optimizer pass (`optimizer.py`) over the AST:

- Constant literal-literal arithmetic/comparison/bitwise expressions are
  evaluated once at "compile" time instead of on every execution (matters
  inside loops and hot functions).
- `if` statements whose condition folds to a literal `true`/`false` are
  reduced to just the live branch.
- Division/modulo are intentionally **not** folded, so a division by a
  constant zero still raises the expected runtime error rather than
  failing silently at compile time.
- Never changes program *behavior* — only *when* work happens — so it's
  safe to leave on by default. Disable with `--no-optimize` to compare.

### Bytecode Compiler + VM (experimental)

`mx --vm script.mx` compiles the program (`compiler.py`) to a flat
instruction tape and runs it on a stack-based VM (`vm.py`) instead of
walking the AST recursively. Three things make this meaningfully faster
for CPU-heavy code:

1. **Flat dispatch instead of recursive tree-walking** — one dispatch per
   instruction instead of a chain of nested `eval_expr`/`exec_stmt` Python
   calls per AST node.
2. **Real jump instructions for control flow** — `break`/`continue`/loops
   compile to `JUMP`s, instead of the tree-walker's approach of raising and
   catching Python exceptions for every loop exit.
3. **Slot-based locals (v4.0)** — function-local variables are resolved
   to array indices at compile time and stored in a flat per-call `locals`
   list, instead of dict-based `Env` lookups walking a scope chain.
   Closures over enclosing functions' locals use an upvalue system (the
   same design CPython and Lua use): a nested function records, for each
   free variable it references, whether to capture it from its
   immediately-enclosing function's local slot or from that function's
   own upvalues — chaining correctly through arbitrarily deep nesting.
   Every local is boxed in a small `Cell` object (not just captured ones,
   to keep the compiler single-pass), and a fresh `Cell` is created on
   every `let`/`for`-iteration, so per-iteration closures still each
   capture their own value:
   ```mx
   fn make_fns() {
       let fns = []
       for i in range(3) { fns.push(|| i * 10) }
       return fns
   }
   // fns[0]() == 0, fns[1]() == 10, fns[2]() == 20 — each closure kept
   // its own iteration's `i`, not a final shared value.
   ```
   Module-level ("global") variables are deliberately left name-based,
   resolved through the same `Env` the tree-walking interpreter uses —
   globals are naturally a symbol table in every language, and this
   avoids invasive changes to how builtins, imports, and top-level state
   are looked up elsewhere.

On a recursive Fibonacci benchmark (`examples/bench_fib.mx`, `fib(27)`),
the slot-based VM measured **~2x faster** than the tree-walking
interpreter, and a further **~10-20% faster** than an earlier
dict-Env-based version of the same VM, on the reference machine used
during development — the gain from slots is largest on variable-access-
heavy loops rather than call-heavy recursion. Your numbers will vary by
hardware and Python version — measure it yourself:

```bash
time mx examples/bench_fib.mx
time mx --vm examples/bench_fib.mx
```

**`try`/`catch` (v4.0, no `finally`).** The VM now also supports plain
`try`/`catch`. `try`/`finally` (or `try`/`catch`/`finally`) still falls
back to the tree-walking interpreter: making `finally` run correctly
across an early `return`/`break`/`continue` needs a "pending action"
mechanism (similar to CPython's `SETUP_FINALLY`/`END_FINALLY`), which is
a sharp correctness edge deliberately left for a future pass rather than
risk silently skipping a `finally` block.

**Scope.** The compiler supports literals, variables, arithmetic/logical/
bitwise/comparison operators, arrays, dicts, f-strings, ternary, `if`/
`while`/`for`, functions (including recursion and closures), lambdas,
`break`/`continue`/`return`, `try`/`catch` (without `finally`), and
(v4.1) **class declarations, `new`, structs, and instance member
access/calls**.

**Classes (v4.1).** `class`, `extends`, `new ClassName(...)`,
`new StructName { ... }`, field/method access, `public`/`private`/
`protected`, and `final` all compile and run on the VM. One important
nuance: **method bodies themselves are never compiled to bytecode** —
they still run through the tree-walking interpreter's method-call
machinery (`_call_method`), the same as always, since a method needs a
real closure `Env` for `self`/`super`, which VM function frames
deliberately don't have (see "Slot-based locals" above). This means
`--vm` still gives you the flat-dispatch/jump-based speedup for the
control flow *around* your objects — loops, arithmetic, the calling code
— but a hot loop that's dominated by method calls (e.g. `v = v.add(u)` in
a loop) won't see much net speedup, because the expensive part (the
method body) runs identically either way. Classes declared *inside* a
function body still fall back entirely, for the same closure-Env reason.

`match`, enums, `import`, and `try`/`finally` remain the out-of-scope
constructs. Compiling one of these raises `compiler.Unsupported`, which
`mx --vm` catches automatically and falls back to running the whole
program on the full tree-walking interpreter — so **every** MX program
still runs correctly whether or not `--vm` can accelerate it. You'll see
a one-line note on stderr when that happens:

```
[vm] falling back to the tree-walking interpreter: statement type 'MatchStmt' is not supported by the VM
```

VM-compiled functions/lambdas interoperate transparently with the
tree-walking interpreter's runtime (e.g. you can pass a VM-compiled
lambda into `array.map(...)`, which is implemented in `interpreter.py`,
and a VM-compiled function can freely construct and use class instances
whose methods run via the tree-walker underneath).

---

## Testing

```bash
pip install pytest
pytest -q
```

`tests/test_mx.py` covers arithmetic, closures, control flow, arrays,
maps, structs, classes/inheritance, exceptions, lambdas, f-strings,
bitwise operators, type enforcement, access control, `final`,
null-safety, enums, destructuring, match guards/patterns/exhaustiveness,
and the constant-folding optimizer. `tests/test_vm.py` covers the
bytecode compiler + VM — parity checks against the tree-walking
interpreter, fallback behavior, nested-loop scope regressions, slot/
upvalue closures, shadowing, const-locals, try/catch inside loops, and
(v4.1) classes/structs/inheritance/access-control running on the VM.
`tests/test_typechecker.py` covers the static checker, including
exhaustiveness. 110 tests total, all passing.

---

## Roadmap (v5.0)

- Widen the VM's supported subset to `match`, enums, and `try`/`finally`
  (the latter needs a pending-action mechanism for correctness)
- Compile method bodies themselves to bytecode (currently they always
  run via the tree-walker even when called from VM-compiled code) — this
  is what would make class-heavy hot loops actually faster under `--vm`
- Full whole-program type inference (beyond literal-level checking)
- Generics & structural interfaces
- Package manager & module registry
- VS Code extension / Language Server Protocol
- Dead-code elimination beyond constant `if` branches
- `mut`/immutability-by-default (a bigger ergonomics/semantics decision,
  deliberately deferred rather than bolted on)
- Async/coroutines
