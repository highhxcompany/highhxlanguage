"""
MX Language Bytecode VM  (v4.0, experimental)

Executes Chunks produced by compiler.py.

v4.0 change: function-local variables are now stored in a flat,
array-indexed `locals` list per call frame instead of a dict-based Env —
this is the real latency win (list indexing vs. dict lookups + Env-chain
walks). Every local slot holds a `Cell` (a tiny mutable box) rather than
the raw value directly; this is what makes closures work correctly:
when a nested function captures an enclosing local, it gets a reference
to that Cell (an "upvalue"), so later mutations by either side stay in
sync, and a fresh Cell is created on every `let`/`for`-iteration so
per-iteration closures (e.g. `for i in range(3) { fns.push(|| i) }`)
still each capture their own value — exactly matching the tree-walking
interpreter's per-iteration Env semantics.

Module-level ("global") variables are still resolved by name through the
tree-walking interpreter's Env, for the same reasons described in
compiler.py.

v4.0 also adds VM support for plain `try`/`catch` (no `finally` — see
compiler.py's `_compile_try` docstring for why that's excluded).

Enable with `mx --vm script.mx`. Anything outside the compiler's
supported subset raises `compiler.Unsupported`, which the CLI catches to
fall back to the full tree-walking interpreter — so every program still
runs correctly, VM or not.
"""

from interpreter import (
    MXArray, MXMap, MXNull, NULL, RuntimeError_, MXThrow, Env, MXBuiltin, MXStruct, MXClass,
)
from compiler import (
    Chunk, NullMarker, FunctionProto,
    LOAD_CONST, LOAD_NAME, STORE_NAME, DECLARE, BINARY, UNARY,
    LOAD_LOCAL, STORE_LOCAL, DECLARE_LOCAL, LOAD_UPVALUE, STORE_UPVALUE,
    BUILD_ARRAY, BUILD_DICT, BUILD_FSTR, INDEX_GET, SET_INDEX,
    MEMBER_GET, SAFE_MEMBER, SET_MEMBER, CALL, POP, DUP, JUMP,
    JUMP_IF_FALSE_POP, JUMP_IF_FALSE_KEEP, JUMP_IF_TRUE_KEEP,
    JUMP_IF_NULL_KEEP, RETURN, MAKE_FUNCTION, ENTER_SCOPE, EXIT_SCOPE,
    GET_ITER, FOR_ITER, POP_ITER, BREAK, CONTINUE,
    SETUP_TRY, POP_TRY, THROW,
    DEFINE_CLASS, DEFINE_STRUCT, NEW_INSTANCE, BUILD_STRUCT,
)


class Cell:
    """A tiny mutable box for one local variable's value. Boxing every
    local (not just captured ones) keeps the compiler simple — it never
    has to do a second pass to discover which slots get closed over — at
    the cost of one extra attribute lookup per local access, which is
    still far cheaper than a dict-based Env lookup."""
    __slots__ = ('value', 'is_const', 'name')

    def __init__(self, value, is_const=False, name=None):
        self.value = value
        self.is_const = is_const
        self.name = name


class VMFunction:
    """A bytecode-compiled function or lambda value."""
    __slots__ = ('proto', 'upvalues', 'closure_env')

    def __init__(self, proto: FunctionProto, upvalues, closure_env):
        self.proto = proto
        self.upvalues = upvalues        # list of Cell, resolved at creation time
        self.closure_env = closure_env  # Env active at creation (module-level fallback scope)

    def __repr__(self):
        return f"<fn {self.proto.name} (compiled)>"


class VM:
    def __init__(self, interpreter):
        self.interp = interpreter

    def run_program(self, chunk: Chunk, env: Env):
        return self.run(chunk, env)

    # ── Core execution loop ──────────────────────────────────────────────

    def run(self, chunk: Chunk, env: Env, frame_locals=None, frame_upvalues=None):
        interp = self.interp
        code = chunk.code
        consts = chunk.consts
        stack = []
        env_stack = [env]
        iter_stack = []
        handler_stack = []   # list of catch addresses (module-level or function-level)
        locals_ = frame_locals if frame_locals is not None else []
        upvalues = frame_upvalues if frame_upvalues is not None else []
        pc = 0

        while True:
            try:
                op, arg = code[pc]
                pc += 1

                if op == LOAD_CONST:
                    const = consts[arg]
                    stack.append(NULL if const is NullMarker else const)

                elif op == LOAD_NAME:
                    stack.append(env_stack[-1].get(arg))

                elif op == STORE_NAME:
                    env_stack[-1].assign(arg, stack[-1])

                elif op == DECLARE:
                    name, is_const, type_hint = arg
                    val = stack.pop()
                    if type_hint is not None:
                        interp._check_type(val, type_hint, f"variable '{name}'")
                    env_stack[-1].set(name, val, const=is_const)

                elif op == LOAD_LOCAL:
                    cell = locals_[arg]
                    if cell is None:
                        raise RuntimeError_("Local variable used before its declaration")
                    stack.append(cell.value)

                elif op == STORE_LOCAL:
                    cell = locals_[arg]
                    if cell is None:
                        raise RuntimeError_("Local variable used before its declaration")
                    if cell.is_const:
                        raise RuntimeError_(f"Cannot reassign const '{cell.name}'")
                    cell.value = stack[-1]

                elif op == DECLARE_LOCAL:
                    slot, is_const, type_hint, name = arg
                    val = stack.pop()
                    if type_hint is not None:
                        interp._check_type(val, type_hint, f"variable '{name}'")
                    locals_[slot] = Cell(val, is_const=is_const, name=name)

                elif op == LOAD_UPVALUE:
                    stack.append(upvalues[arg].value)

                elif op == STORE_UPVALUE:
                    cell = upvalues[arg]
                    if cell.is_const:
                        raise RuntimeError_(f"Cannot reassign const '{cell.name}'")
                    cell.value = stack[-1]

                elif op == BINARY:
                    b = stack.pop(); a = stack.pop()
                    if arg == '..':
                        stack.append(MXArray(list(range(int(a), int(b)))))
                    else:
                        stack.append(interp.apply_binop(arg, a, b))

                elif op == UNARY:
                    v = stack.pop()
                    if arg == '__tostr__':
                        stack.append(interp._to_str(v))
                    else:
                        stack.append(interp.apply_unary(arg, v))

                elif op == BUILD_ARRAY:
                    n = arg
                    if n:
                        elems = stack[-n:]; del stack[-n:]
                    else:
                        elems = []
                    stack.append(MXArray(list(elems)))

                elif op == BUILD_DICT:
                    n = arg
                    data = {}
                    if n:
                        items = stack[-2 * n:]; del stack[-2 * n:]
                        for i in range(0, len(items), 2):
                            data[items[i]] = items[i + 1]
                    stack.append(MXMap(data))

                elif op == BUILD_FSTR:
                    n = arg
                    if n:
                        parts = stack[-n:]; del stack[-n:]
                    else:
                        parts = []
                    stack.append(''.join(parts))

                elif op == INDEX_GET:
                    idx = stack.pop(); obj = stack.pop()
                    stack.append(interp.get_index(obj, idx))

                elif op == SET_INDEX:
                    val = stack.pop(); idx = stack.pop(); obj = stack.pop()
                    interp.set_index(obj, idx, val)
                    stack.append(val)

                elif op == MEMBER_GET:
                    obj = stack.pop()
                    stack.append(interp._member_get(obj, arg, env_stack[-1]))

                elif op == SAFE_MEMBER:
                    obj = stack.pop()
                    if isinstance(obj, MXNull):
                        stack.append(NULL)
                    else:
                        stack.append(interp._member_get(obj, arg, env_stack[-1]))

                elif op == SET_MEMBER:
                    val = stack.pop(); obj = stack.pop()
                    interp.set_member(obj, arg, val, env_stack[-1])
                    stack.append(val)

                elif op == CALL:
                    n = arg
                    if n:
                        args = stack[-n:]; del stack[-n:]
                    else:
                        args = []
                    fn = stack.pop()
                    stack.append(self.call_value(fn, args))

                elif op == POP:
                    stack.pop()

                elif op == DUP:
                    stack.append(stack[-1])

                elif op == JUMP:
                    pc = arg

                elif op == JUMP_IF_FALSE_POP:
                    if not interp._truthy(stack.pop()):
                        pc = arg

                elif op == JUMP_IF_FALSE_KEEP:
                    if not interp._truthy(stack[-1]):
                        pc = arg

                elif op == JUMP_IF_TRUE_KEEP:
                    if interp._truthy(stack[-1]):
                        pc = arg

                elif op == JUMP_IF_NULL_KEEP:
                    if isinstance(stack[-1], MXNull):
                        pc = arg

                elif op == RETURN:
                    return stack.pop()

                elif op == MAKE_FUNCTION:
                    proto = consts[arg]
                    resolved = []
                    for kind, idx in proto.upvalues:
                        resolved.append(locals_[idx] if kind == 'local' else upvalues[idx])
                    stack.append(VMFunction(proto=proto, upvalues=resolved, closure_env=env_stack[-1]))

                elif op == ENTER_SCOPE:
                    env_stack.append(env_stack[-1].child())

                elif op == EXIT_SCOPE:
                    env_stack.pop()

                elif op == GET_ITER:
                    iterable = stack.pop()
                    iter_stack.append(iter(interp._to_iter(iterable)))

                elif op == FOR_ITER:
                    try:
                        stack.append(next(iter_stack[-1]))
                    except StopIteration:
                        iter_stack.pop()
                        pc = arg

                elif op == POP_ITER:
                    iter_stack.pop()

                elif op == BREAK:
                    pc = arg

                elif op == CONTINUE:
                    pc = arg

                elif op == SETUP_TRY:
                    handler_stack.append(arg)

                elif op == POP_TRY:
                    handler_stack.pop()

                elif op == THROW:
                    raise MXThrow(stack.pop())

                elif op == DEFINE_CLASS:
                    class_decl = consts[arg]
                    stack.append(interp.build_class(class_decl, env_stack[-1]))

                elif op == DEFINE_STRUCT:
                    name, fields = arg
                    interp.struct_defs[name] = fields
                    stack.append(name)

                elif op == NEW_INSTANCE:
                    n = arg
                    if n:
                        args = stack[-n:]; del stack[-n:]
                    else:
                        args = []
                    klass = stack.pop()
                    if not isinstance(klass, MXClass):
                        raise RuntimeError_(f"'{interp._to_str(klass)}' is not a class")
                    stack.append(interp.instantiate(klass, args))

                elif op == BUILD_STRUCT:
                    struct_name, field_names = arg
                    n = len(field_names)
                    if n:
                        values = stack[-n:]; del stack[-n:]
                    else:
                        values = []
                    if struct_name not in interp.struct_defs:
                        raise RuntimeError_(f"Unknown struct type: '{struct_name}'")
                    stack.append(MXStruct(type_name=struct_name, fields=dict(zip(field_names, values))))

                else:
                    raise RuntimeError_(f"Unknown VM opcode: {op}")

            except (MXThrow, RuntimeError_) as e:
                if not handler_stack:
                    raise
                catch_addr = handler_stack.pop()
                value = e.value if isinstance(e, MXThrow) else e.msg
                stack.append(value)
                pc = catch_addr

    # ── Calling convention ───────────────────────────────────────────────

    def call_value(self, fn, args):
        if isinstance(fn, VMFunction):
            return self._call_vm_function(fn, args)
        return self.interp._call(fn, args)

    def _call_vm_function(self, fn: VMFunction, args):
        proto = fn.proto
        if len(args) > len(proto.params):
            raise RuntimeError_(
                f"Too many arguments in call to '{proto.name}' "
                f"(expected at most {len(proto.params)}, got {len(args)})")
        frame_locals = [None] * proto.num_slots
        for i, param in enumerate(proto.params):
            if i < len(args):
                val = args[i]
                if param.type_hint is not None:
                    self.interp._check_type(val, param.type_hint, f"argument '{param.name}' of '{proto.name}'")
                frame_locals[i] = Cell(val, name=param.name)
            elif param.default is not None:
                # Defaults are plain AST expressions, evaluated via the tree
                # interpreter in a throwaway Env seeded with already-bound
                # earlier params (so `fn f(a, b=a+1)` still works).
                default_env = self.interp.globals.child()
                for j in range(i):
                    default_env.set(proto.params[j].name, frame_locals[j].value)
                frame_locals[i] = Cell(self.interp.eval_expr(param.default, default_env), name=param.name)
            else:
                raise RuntimeError_(f"Missing argument '{param.name}' in call to '{proto.name}'")
        return self.run(proto.chunk, fn.closure_env, frame_locals, fn.upvalues)
