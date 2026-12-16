#!/usr/bin/env python3
"""
MX Language — Main Entry Point  (v4.0)
Usage:
    mx                       → Start REPL
    mx script.mx             → Run a .mx file
    mx -c "code here"        → Run inline code
    mx --ast script.mx       → Print the parsed AST and exit
    mx --tokens script.mx    → Print the token stream and exit
    mx --version             → Show version
"""

import sys
import os
import traceback

from lexer import Lexer, LexerError
from parser import Parser, ParseError
from interpreter import Interpreter, RuntimeError_, MXThrow
from optimizer import optimize
from compiler import compile_program, Unsupported as VMUnsupported
from vm import VM
from typechecker import check_program

__version__ = "4.1.0"

BANNER = r"""
  __  ____  __  _
 |  \/  \ \/ / | |    __ _ _ __   __ _ _   _  __ _  __ _  ___
 | |\/| |\  /  | |   / _` | '_ \ / _` | | | |/ _` |/ _` |/ _ \
 | |  | |/  \  | |__| (_| | | | | (_| | |_| | (_| | (_| |  __/
 |_|  |_/_/\_\ |_____\__,_|_| |_|\__, |\__,_|\__,_|\__, |\___|
                                   |___/             |___/
 MX Language v4.0  |  Type 'exit' to quit, 'help' for commands
"""

HELP_TEXT = """
MX Language Quick Reference
─────────────────────────────────────────────────────────────
Variables:    let x = 10          const PI = 3.14
Types:        int  float  str  bool  void  any   (checked at runtime)
Functions:    fn add(a: int, b: int) -> int { return a + b }
Lambdas:      let sq = |x| x * x         let f = || 42
If/Else:      if x > 0 { print("pos") } else { print("neg") }
Ternary:      let msg = x > 0 ? "pos" : "neg"
Null-safety:  let n = maybe?.field        let x = maybe ?? "default"
While:        while x > 0 { x -= 1 }
For loop:     for i in range(10) { print(i) }
Arrays:       let arr = [1, 2, 3]     arr.push(4)   arr.map(|x| x*2)
Maps:         let m = { name: "Manish", age: 21 }   m.get("name")
Structs:      struct Point { x: int  y: int }
              let p = new Point { x: 10, y: 20 }
Classes:      class Animal { let name  fn speak() { print(self.name) } }
              class Dog extends Animal { fn init(n) { super(n) } }
              let d = new Dog("Rex")   d.speak()
Access ctrl:  private let balance = 0     private fn helper() { }
              public/protected also supported (default: public)
Final:        final class Sealed { }     final fn cannot_override() { }
Enums:        enum Shape { Circle(radius), Rectangle(w, h), Empty }
              let s = Shape.Circle(5)
              match s { case Shape.Circle(r) { print(r) } default { } }
Destructure:  let [a, b] = [1, 2]        let { name, age } = user
Exceptions:   try { throw "oops" } catch (e) { print(e) } finally { }
Match:        match x { case 1 { print("one") } default { print("?") } }
              match n { case x if x < 0 { } case [a, b] { } case {k} { } }
              (guards, array/dict patterns; enum matches must be exhaustive
              or have a 'default', checked at runtime and by --check)
F-strings:    let name = "Manish"   print(f"Hello, {name}!")
Import:       import math                  (sqrt, sin, cos, PI ...)
              import "utils.mx"            (local file import)
Comments:     // single line   /* multi line */   # hash style
─────────────────────────────────────────────────────────────
Modules: math  string  random  time  json  os
Builtins: print input len type int float str bool range push pop
          append contains keys sqrt abs max min floor ceil round
          sum assert dict array json_stringify json_parse
          read_file write_file file_exists exit
Flags: --ast --tokens --version --no-optimize (disable constant folding)
       --vm (bytecode VM with slot-based locals, upvalue closures,
             try/catch, and classes/structs; ~2x faster on recursive/
             loop-heavy code. Method bodies still run via the tree-
             walker either way, so class-heavy hot loops see less gain
             than pure algorithmic code. Falls back automatically to the
             tree-walking interpreter for match, enums, try/finally, and
             imports, and for classes declared inside a function body)
       --check (best-effort static type checker; reports issues, doesn't run)
"""


def run_source(source: str, interpreter: Interpreter, filename="<input>", no_optimize=False, use_vm=False):
    try:
        lexer = Lexer(source, filename)
        tokens = lexer.tokenize()
        parser = Parser(tokens)
        ast = parser.parse()
        if not no_optimize:
            ast = optimize(ast)
        if use_vm:
            try:
                chunk = compile_program(ast)
            except VMUnsupported as e:
                print(f"[vm] falling back to the tree-walking interpreter: {e}", file=sys.stderr)
                chunk = None
            if chunk is not None:
                VM(interpreter).run(chunk, interpreter.globals)
                return True
        interpreter.run(ast)
        return True
    except LexerError as e:
        print(f"\n{e}", file=sys.stderr)
    except ParseError as e:
        print(f"\n{e}", file=sys.stderr)
    except RuntimeError_ as e:
        print(f"\n{e}", file=sys.stderr)
    except MXThrow as e:
        print(f"\n[Uncaught Exception] {interpreter._to_str(e.value)}", file=sys.stderr)
    except SystemExit:
        raise
    except RecursionError:
        print("\n[Runtime Error] Maximum recursion depth exceeded (stack overflow)", file=sys.stderr)
    except Exception as e:
        print(f"\n[Internal Error] {e}", file=sys.stderr)
        if os.getenv("MX_DEBUG"):
            traceback.print_exc()
    return False


def dump_tokens(source: str):
    try:
        for tok in Lexer(source).tokenize():
            print(tok)
    except LexerError as e:
        print(f"\n{e}", file=sys.stderr)
        sys.exit(1)


def dump_ast(source: str):
    try:
        tokens = Lexer(source).tokenize()
        ast = Parser(tokens).parse()
        for stmt in ast.body:
            print(stmt)
    except (LexerError, ParseError) as e:
        print(f"\n{e}", file=sys.stderr)
        sys.exit(1)


def check_types(source: str):
    try:
        tokens = Lexer(source).tokenize()
        ast = Parser(tokens).parse()
    except (LexerError, ParseError) as e:
        print(f"\n{e}", file=sys.stderr)
        sys.exit(1)
    issues = check_program(ast)
    if not issues:
        print("No issues found (best-effort static check — see typechecker.py for scope).")
        return
    print(f"{len(issues)} potential issue(s) found:\n")
    for issue in issues:
        print(f"  - {issue}")


def run_file(path: str, mode=None, no_optimize=False, use_vm=False):
    if not os.path.exists(path):
        print(f"[Error] File not found: {path}", file=sys.stderr)
        sys.exit(1)
    with open(path, 'r', encoding='utf-8') as f:
        source = f.read()

    if mode == 'tokens':
        dump_tokens(source); return
    if mode == 'ast':
        dump_ast(source); return
    if mode == 'check':
        check_types(source); return

    base_dir = os.path.dirname(os.path.abspath(path))
    interpreter = Interpreter(base_dir=base_dir)
    ok = run_source(source, interpreter, filename=path, no_optimize=no_optimize, use_vm=use_vm)
    if not ok:
        sys.exit(1)


def run_repl():
    print(BANNER)
    interpreter = Interpreter()
    buf = []
    depth = 0

    while True:
        prompt = "mx> " if depth == 0 else "... "
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break

        stripped = line.strip()

        if depth == 0 and stripped in ('exit', 'quit', 'q'):
            print("Bye!")
            break
        if depth == 0 and stripped == 'help':
            print(HELP_TEXT)
            continue
        if depth == 0 and stripped == 'clear':
            os.system('cls' if os.name == 'nt' else 'clear')
            continue

        buf.append(line)
        depth += line.count('{') - line.count('}')
        depth = max(0, depth)

        if depth == 0:
            source = '\n'.join(buf)
            buf.clear()
            if source.strip():
                run_source(source, interpreter, "<repl>")


def main():
    args = sys.argv[1:]

    if not args:
        run_repl()
        return
    if args[0] in ('-h', '--help'):
        print(HELP_TEXT)
        return
    if args[0] in ('-v', '--version'):
        print(f"MX Language v{__version__}")
        return
    if args[0] == '-c' and len(args) >= 2:
        interp = Interpreter()
        run_source(args[1], interp)
        return
    if args[0] == '--tokens' and len(args) >= 2:
        run_file(args[1], mode='tokens')
        return
    if args[0] == '--ast' and len(args) >= 2:
        run_file(args[1], mode='ast')
        return
    if args[0] == '--check' and len(args) >= 2:
        run_file(args[1], mode='check')
        return
    no_optimize = '--no-optimize' in args
    use_vm = '--vm' in args
    files = [a for a in args if not a.startswith('--')]
    if not files:
        print(HELP_TEXT)
        return
    run_file(files[0], no_optimize=no_optimize, use_vm=use_vm)


if __name__ == '__main__':
    sys.setrecursionlimit(10000)
    main()
