"""
MX Language Bytecode Compiler  (v4.0, experimental)

Compiles a Program's AST into a flat instruction tape (a "Chunk") for
execution by vm.py's stack-based VM, instead of walking the tree
recursively on every execution.

v4.0 change: function-local variables now compile to array-indexed
*slots* resolved at compile time, instead of dict-based Env lookups —
this is the real latency win over a naive tree-walker. Closures over
enclosing functions' locals use an upvalue system (the same design
CPython and Lua use): a nested function records, for each free variable
it references, whether to capture it from its immediately-enclosing
function's local slot or from that function's own upvalues (chaining
through multiple levels of nesting). Module-level ("global") variables
are deliberately left name-based, resolved through the same Env used by
the tree-walking interpreter — globals are naturally a symbol table in
every language, and keeping them name-based avoids invasive changes to
how builtins, imports, and top-level state are looked up elsewhere.

Scope: this compiles the "core" of MX — literals, variables, arithmetic /
logical / bitwise / comparison operators, arrays, dicts, f-strings,
ternary, functions (incl. recursion & closures), calls, if/while/for,
break/continue/return, and now try/catch/throw (v4.0). Classes, structs,
match, and imports remain out of scope — compiling them raises
`Unsupported`, which the CLI catches to transparently fall back to the
full tree-walking interpreter, so *every* MX program still runs correctly
either way.
"""

from ast_nodes import *


class Unsupported(Exception):
    """Raised when the compiler hits a construct outside the VM's supported
    subset. Callers should catch this and fall back to the tree-walking
    interpreter — it is not a language error."""
    pass


# ── Opcodes ───────────────────────────────────────────────────────────────

LOAD_CONST   = 'LOAD_CONST'    # arg: index into consts pool
LOAD_NAME    = 'LOAD_NAME'     # arg: variable name (str) — GLOBAL access via Env
STORE_NAME   = 'STORE_NAME'    # arg: variable name (str) — GLOBAL access via Env
DECLARE      = 'DECLARE'       # arg: (name, is_const, type_hint) — GLOBAL (let/const)
LOAD_LOCAL   = 'LOAD_LOCAL'    # arg: slot index (function-local)
STORE_LOCAL  = 'STORE_LOCAL'   # arg: slot index (function-local)
DECLARE_LOCAL = 'DECLARE_LOCAL'  # arg: (slot, is_const, type_hint, name)
LOAD_UPVALUE  = 'LOAD_UPVALUE'   # arg: upvalue index
STORE_UPVALUE = 'STORE_UPVALUE'  # arg: upvalue index
BINARY       = 'BINARY'        # arg: op string
UNARY        = 'UNARY'         # arg: op string
BUILD_ARRAY  = 'BUILD_ARRAY'   # arg: element count
BUILD_DICT   = 'BUILD_DICT'    # arg: pair count
BUILD_FSTR   = 'BUILD_FSTR'    # arg: number of parts (each part pre-pushed as a string)
INDEX_GET    = 'INDEX_GET'
SET_INDEX    = 'SET_INDEX'     # pops val, idx, obj -> obj[idx] = val ; pushes val
MEMBER_GET   = 'MEMBER_GET'    # arg: attr name
SAFE_MEMBER  = 'SAFE_MEMBER'   # arg: attr name  (obj?.attr)
SET_MEMBER   = 'SET_MEMBER'    # arg: attr name  ; pops val, obj -> obj.attr = val ; pushes val
CALL         = 'CALL'          # arg: number of positional args
POP          = 'POP'
DUP          = 'DUP'
JUMP         = 'JUMP'                        # arg: absolute address
JUMP_IF_FALSE_POP   = 'JUMP_IF_FALSE_POP'    # pops value, jumps if falsy
JUMP_IF_FALSE_KEEP  = 'JUMP_IF_FALSE_KEEP'   # peeks; jumps (keeping value) if falsy (and)
JUMP_IF_TRUE_KEEP   = 'JUMP_IF_TRUE_KEEP'    # peeks; jumps (keeping value) if truthy (or)
JUMP_IF_NULL_KEEP   = 'JUMP_IF_NULL_KEEP'    # peeks; jumps if MXNull (??)
RETURN       = 'RETURN'
MAKE_FUNCTION = 'MAKE_FUNCTION'  # arg: index into consts pool (a FunctionProto)
ENTER_SCOPE  = 'ENTER_SCOPE'    # module-level blocks only (Env-based)
EXIT_SCOPE   = 'EXIT_SCOPE'     # module-level blocks only (Env-based)
GET_ITER     = 'GET_ITER'
FOR_ITER     = 'FOR_ITER'      # arg: jump-to address on exhaustion
POP_ITER     = 'POP_ITER'      # pops the current for-loop iterator (used when breaking out early)
BREAK        = 'BREAK'         # arg: patched to a JUMP address at loop end
CONTINUE     = 'CONTINUE'      # arg: jump address (loop's continue target)
SETUP_TRY    = 'SETUP_TRY'     # arg: catch address
POP_TRY      = 'POP_TRY'       # pops the current exception handler frame
THROW        = 'THROW'         # pops a value, raises it as an MX exception
DEFINE_CLASS = 'DEFINE_CLASS'  # arg: index into consts pool (the ClassDecl AST node)
DEFINE_STRUCT = 'DEFINE_STRUCT'  # arg: (name, fields) — registers a struct type
NEW_INSTANCE = 'NEW_INSTANCE'  # arg: (class_name, arg_count)
BUILD_STRUCT = 'BUILD_STRUCT'  # arg: (struct_name, [field_names])


class Chunk:
    __slots__ = ('code', 'consts', 'name')

    def __init__(self, name='<chunk>'):
        self.code = []       # list of [op, arg]
        self.consts = []     # constant pool
        self.name = name

    def emit(self, op, arg=None):
        self.code.append([op, arg])
        return len(self.code) - 1

    def add_const(self, value):
        self.consts.append(value)
        return len(self.consts) - 1

    def here(self):
        return len(self.code)

    def patch(self, idx, addr):
        self.code[idx][1] = addr


class _LoopCtx:
    __slots__ = ('break_jumps', 'continue_target', 'base_depth', 'is_for', 'try_base_depth')

    def __init__(self):
        self.break_jumps = []
        self.continue_target = None
        self.base_depth = 0     # module-level scope-depth bookkeeping (unused in functions)
        self.is_for = False
        self.try_base_depth = 0  # open try-handlers at loop entry (for break/continue unwinding)


class _NullMarker:
    def __repr__(self): return "<null-marker>"


NullMarker = _NullMarker()


class FunctionProto:
    """An eagerly-compiled function: params + its own bytecode Chunk, plus
    slot/upvalue metadata for the slot-based locals model."""
    __slots__ = ('name', 'params', 'chunk', 'num_slots', 'upvalues')

    def __init__(self, name, params, chunk, num_slots, upvalues):
        self.name = name
        self.params = params
        self.chunk = chunk
        self.num_slots = num_slots       # total local slot count for this frame
        self.upvalues = upvalues         # list of ('local', idx) | ('upvalue', idx)

    def __repr__(self):
        return f"<proto {self.name}>"


class FuncCtx:
    """Compile-time bookkeeping for one function's slot/upvalue resolution."""
    __slots__ = ('parent', 'scopes', 'num_slots', 'upvalues', 'upvalue_map')

    def __init__(self, parent):
        self.parent = parent          # enclosing FuncCtx, or None
        self.scopes = []              # stack of dict(name -> slot index)
        self.num_slots = 0
        self.upvalues = []            # list of ('local', idx) | ('upvalue', idx)
        self.upvalue_map = {}         # name -> upvalue index (dedupe)

    def push_scope(self):
        self.scopes.append({})

    def pop_scope(self):
        self.scopes.pop()

    def declare(self, name):
        slot = self.num_slots
        self.num_slots += 1
        self.scopes[-1][name] = slot
        return slot

    def resolve_local(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None


def _resolve(ctx: FuncCtx, name: str):
    """Resolve `name` against a function context chain.
    Returns ('local', idx) | ('upvalue', idx) | ('global', name)."""
    slot = ctx.resolve_local(name)
    if slot is not None:
        return ('local', slot)
    if ctx.parent is None:
        return ('global', name)
    parent_result = _resolve(ctx.parent, name)
    if parent_result[0] == 'global':
        return ('global', name)
    if name in ctx.upvalue_map:
        return ('upvalue', ctx.upvalue_map[name])
    descriptor = ('local', parent_result[1]) if parent_result[0] == 'local' else ('upvalue', parent_result[1])
    idx = len(ctx.upvalues)
    ctx.upvalues.append(descriptor)
    ctx.upvalue_map[name] = idx
    return ('upvalue', idx)


class Compiler:
    def __init__(self):
        self.loop_stack = []
        self.scope_depth = 0     # module-level Env scope depth (for break/continue unwinding)
        self.func_stack = []     # stack of FuncCtx; empty => compiling module-level code
        self.try_depth = 0       # number of currently-open SETUP_TRY handlers (any context)

    # ── Entry points ─────────────────────────────────────────────────────

    def compile_function(self, decl: FnDecl) -> FunctionProto:
        parent_ctx = self.func_stack[-1] if self.func_stack else None
        ctx = FuncCtx(parent_ctx)
        self.func_stack.append(ctx)
        saved_loops, self.loop_stack = self.loop_stack, []
        saved_try_depth, self.try_depth = self.try_depth, 0

        ctx.push_scope()
        for param in decl.params:
            ctx.declare(param.name)

        chunk = Chunk(name=decl.name)
        for stmt in decl.body.stmts:
            self._compile_stmt(stmt, chunk)
        ctx.pop_scope()

        chunk.emit(LOAD_CONST, chunk.add_const(NullMarker))
        chunk.emit(RETURN)

        self.loop_stack = saved_loops
        self.try_depth = saved_try_depth
        self.func_stack.pop()
        return FunctionProto(name=decl.name, params=decl.params, chunk=chunk,
                              num_slots=ctx.num_slots, upvalues=ctx.upvalues)

    def compile_program(self, program: Program) -> Chunk:
        chunk = Chunk(name='<module>')
        self.loop_stack = []
        self.scope_depth = 0
        self.func_stack = []
        for stmt in program.body:
            self._compile_stmt(stmt, chunk)
        chunk.emit(LOAD_CONST, chunk.add_const(NullMarker))
        chunk.emit(RETURN)
        return chunk

    # ── Statements ───────────────────────────────────────────────────────

    def _in_function(self):
        return bool(self.func_stack)

    def _compile_block(self, block: Block, chunk: Chunk, new_scope=True):
        if self._in_function():
            if new_scope:
                self.func_stack[-1].push_scope()
            for stmt in block.stmts:
                self._compile_stmt(stmt, chunk)
            if new_scope:
                self.func_stack[-1].pop_scope()
        else:
            if new_scope:
                chunk.emit(ENTER_SCOPE)
                self.scope_depth += 1
            for stmt in block.stmts:
                self._compile_stmt(stmt, chunk)
            if new_scope:
                chunk.emit(EXIT_SCOPE)
                self.scope_depth -= 1

    def _compile_stmt(self, stmt, chunk: Chunk):
        t = type(stmt)

        if t is ExprStmt:
            self._compile_expr(stmt.expr, chunk)
            chunk.emit(POP)

        elif t is VarDecl:
            if stmt.value is not None:
                self._compile_expr(stmt.value, chunk)
            else:
                chunk.emit(LOAD_CONST, chunk.add_const(NullMarker))
            if self._in_function():
                slot = self.func_stack[-1].declare(stmt.name)
                chunk.emit(DECLARE_LOCAL, (slot, stmt.is_const, stmt.type_hint, stmt.name))
            else:
                chunk.emit(DECLARE, (stmt.name, stmt.is_const, stmt.type_hint))

        elif t is Block:
            self._compile_block(stmt, chunk)

        elif t is IfStmt:
            self._compile_expr(stmt.condition, chunk)
            jf = chunk.emit(JUMP_IF_FALSE_POP, None)
            self._compile_block(stmt.then_block, chunk)
            jend = chunk.emit(JUMP, None)
            chunk.patch(jf, chunk.here())
            if stmt.else_block:
                if isinstance(stmt.else_block, Block):
                    self._compile_block(stmt.else_block, chunk)
                else:
                    self._compile_stmt(stmt.else_block, chunk)
            chunk.patch(jend, chunk.here())

        elif t is WhileStmt:
            in_fn = self._in_function()
            loop_start = chunk.here()
            self._compile_expr(stmt.condition, chunk)
            jf = chunk.emit(JUMP_IF_FALSE_POP, None)
            if in_fn:
                self.func_stack[-1].push_scope()
            else:
                chunk.emit(ENTER_SCOPE)
                self.scope_depth += 1
            ctx = _LoopCtx(); ctx.continue_target = loop_start; ctx.base_depth = self.scope_depth
            ctx.try_base_depth = self.try_depth
            self.loop_stack.append(ctx)
            for s in stmt.body.stmts:
                self._compile_stmt(s, chunk)
            self.loop_stack.pop()
            if in_fn:
                self.func_stack[-1].pop_scope()
            else:
                chunk.emit(EXIT_SCOPE)
                self.scope_depth -= 1
            chunk.emit(JUMP, loop_start)
            end = chunk.here()
            chunk.patch(jf, end)
            for bidx in ctx.break_jumps:
                chunk.patch(bidx, end)

        elif t is ForStmt:
            in_fn = self._in_function()
            self._compile_expr(stmt.iterable, chunk)
            chunk.emit(GET_ITER)
            loop_start = chunk.here()
            fi = chunk.emit(FOR_ITER, None)
            if in_fn:
                self.func_stack[-1].push_scope()
                slot = self.func_stack[-1].declare(stmt.var)
                chunk.emit(DECLARE_LOCAL, (slot, False, None, stmt.var))
            else:
                chunk.emit(ENTER_SCOPE)
                self.scope_depth += 1
                chunk.emit(DECLARE, (stmt.var, False, None))
            ctx = _LoopCtx(); ctx.continue_target = loop_start; ctx.base_depth = self.scope_depth
            ctx.is_for = True
            ctx.try_base_depth = self.try_depth
            self.loop_stack.append(ctx)
            for s in stmt.body.stmts:
                self._compile_stmt(s, chunk)
            self.loop_stack.pop()
            if in_fn:
                self.func_stack[-1].pop_scope()
            else:
                chunk.emit(EXIT_SCOPE)
                self.scope_depth -= 1
            chunk.emit(JUMP, loop_start)
            end = chunk.here()
            chunk.patch(fi, end)
            for bidx in ctx.break_jumps:
                chunk.patch(bidx, end)

        elif t is ReturnStmt:
            if stmt.value is not None:
                self._compile_expr(stmt.value, chunk)
            else:
                chunk.emit(LOAD_CONST, chunk.add_const(NullMarker))
            chunk.emit(RETURN)

        elif t is BreakStmt:
            if not self.loop_stack:
                raise Unsupported("'break' outside a loop")
            ctx = self.loop_stack[-1]
            if not self._in_function():
                for _ in range((self.scope_depth - ctx.base_depth) + 1):
                    chunk.emit(EXIT_SCOPE)
            for _ in range(self.try_depth - ctx.try_base_depth):
                chunk.emit(POP_TRY)
            if ctx.is_for:
                chunk.emit(POP_ITER)
            idx = chunk.emit(BREAK, None)
            ctx.break_jumps.append(idx)

        elif t is ContinueStmt:
            if not self.loop_stack:
                raise Unsupported("'continue' outside a loop")
            ctx = self.loop_stack[-1]
            if not self._in_function():
                for _ in range((self.scope_depth - ctx.base_depth) + 1):
                    chunk.emit(EXIT_SCOPE)
            for _ in range(self.try_depth - ctx.try_base_depth):
                chunk.emit(POP_TRY)
            chunk.emit(CONTINUE, ctx.continue_target)

        elif t is FnDecl:
            proto = self.compile_function(stmt)
            idx = chunk.add_const(proto)
            chunk.emit(MAKE_FUNCTION, idx)
            if self._in_function():
                slot = self.func_stack[-1].declare(stmt.name)
                chunk.emit(DECLARE_LOCAL, (slot, False, None, stmt.name))
            else:
                chunk.emit(DECLARE, (stmt.name, False, None))

        elif t is TryStmt:
            self._compile_try(stmt, chunk)

        elif t is ThrowStmt:
            self._compile_expr(stmt.value, chunk)
            chunk.emit(THROW)

        elif t is ClassDecl:
            if self._in_function():
                raise Unsupported(
                    "class declarations inside functions are not supported by the VM "
                    "(a class's methods need a real closure Env, which VM function "
                    "frames don't have — declare classes at module level)")
            idx = chunk.add_const(stmt)
            chunk.emit(DEFINE_CLASS, idx)
            chunk.emit(DECLARE, (stmt.name, False, None))

        elif t is StructDecl:
            chunk.emit(DEFINE_STRUCT, (stmt.name, stmt.fields))
            if self._in_function():
                slot = self.func_stack[-1].declare(stmt.name)
                chunk.emit(DECLARE_LOCAL, (slot, False, None, stmt.name))
            else:
                chunk.emit(DECLARE, (stmt.name, False, None))

        else:
            raise Unsupported(f"statement type '{t.__name__}' is not supported by the VM")

    def _compile_try(self, stmt: TryStmt, chunk: Chunk):
        if stmt.finally_block is not None:
            # A `finally` that must run even across an early `return`/`break`/
            # `continue` needs a "pending action" mechanism (like CPython's
            # SETUP_FINALLY/END_FINALLY dance) to stay correct. That's a
            # sharp correctness edge — better to fall back to the
            # tree-walking interpreter (which already gets this right) than
            # silently skip the finally block on an early return.
            raise Unsupported("try/finally (or try/catch/finally) is not yet supported by the VM — "
                               "plain try/catch is; the tree-walking interpreter handles finally correctly")
        if stmt.catch_block is None:
            raise Unsupported("try without a catch or finally clause is not supported by the VM")

        setup_idx = chunk.emit(SETUP_TRY, None)
        self.try_depth += 1
        self._compile_block(stmt.try_block, chunk)
        chunk.emit(POP_TRY)
        self.try_depth -= 1
        jend = chunk.emit(JUMP, None)

        catch_addr = chunk.here()
        chunk.patch(setup_idx, catch_addr)
        if self._in_function():
            self.func_stack[-1].push_scope()
            if stmt.catch_var:
                slot = self.func_stack[-1].declare(stmt.catch_var)
                chunk.emit(DECLARE_LOCAL, (slot, False, None, stmt.catch_var))
            else:
                chunk.emit(POP)
            for s in stmt.catch_block.stmts:
                self._compile_stmt(s, chunk)
            self.func_stack[-1].pop_scope()
        else:
            chunk.emit(ENTER_SCOPE)
            self.scope_depth += 1
            if stmt.catch_var:
                chunk.emit(DECLARE, (stmt.catch_var, False, None))
            else:
                chunk.emit(POP)
            for s in stmt.catch_block.stmts:
                self._compile_stmt(s, chunk)
            chunk.emit(EXIT_SCOPE)
            self.scope_depth -= 1
        chunk.patch(jend, chunk.here())

    # ── Expressions ──────────────────────────────────────────────────────

    def _compile_expr(self, expr, chunk: Chunk):
        t = type(expr)

        if t is IntLit or t is FloatLit or t is StringLit or t is BoolLit:
            chunk.emit(LOAD_CONST, chunk.add_const(expr.value))

        elif t is NullLit:
            chunk.emit(LOAD_CONST, chunk.add_const(NullMarker))

        elif t is Ident:
            self._emit_load(expr.name, chunk)

        elif t is FStringLit:
            for tag, val in expr.parts:
                if tag == 'str':
                    chunk.emit(LOAD_CONST, chunk.add_const(val))
                else:
                    self._compile_expr(val, chunk)
                    chunk.emit(UNARY, '__tostr__')
            chunk.emit(BUILD_FSTR, len(expr.parts))

        elif t is ArrayLit:
            for el in expr.elements:
                if isinstance(el, RangeExpr):
                    raise Unsupported("range spread inside an array literal ([a..b]) is not supported by the VM")
                self._compile_expr(el, chunk)
            chunk.emit(BUILD_ARRAY, len(expr.elements))

        elif t is DictLit:
            for k, v in expr.pairs:
                self._compile_expr(k, chunk)
                self._compile_expr(v, chunk)
            chunk.emit(BUILD_DICT, len(expr.pairs))

        elif t is RangeExpr:
            self._compile_expr(expr.start, chunk)
            self._compile_expr(expr.end, chunk)
            chunk.emit(BINARY, '..')

        elif t is Ternary:
            self._compile_expr(expr.cond, chunk)
            jf = chunk.emit(JUMP_IF_FALSE_POP, None)
            self._compile_expr(expr.then_expr, chunk)
            jend = chunk.emit(JUMP, None)
            chunk.patch(jf, chunk.here())
            self._compile_expr(expr.else_expr, chunk)
            chunk.patch(jend, chunk.here())

        elif t is BinOp:
            if expr.op == 'and':
                self._compile_expr(expr.left, chunk)
                j = chunk.emit(JUMP_IF_FALSE_KEEP, None)
                chunk.emit(POP)
                self._compile_expr(expr.right, chunk)
                chunk.patch(j, chunk.here())
            elif expr.op == 'or':
                self._compile_expr(expr.left, chunk)
                j = chunk.emit(JUMP_IF_TRUE_KEEP, None)
                chunk.emit(POP)
                self._compile_expr(expr.right, chunk)
                chunk.patch(j, chunk.here())
            elif expr.op == '??':
                self._compile_expr(expr.left, chunk)
                j = chunk.emit(JUMP_IF_NULL_KEEP, None)
                jend = chunk.emit(JUMP, None)
                chunk.patch(j, chunk.here())
                chunk.emit(POP)
                self._compile_expr(expr.right, chunk)
                chunk.patch(jend, chunk.here())
            else:
                self._compile_expr(expr.left, chunk)
                self._compile_expr(expr.right, chunk)
                chunk.emit(BINARY, expr.op)

        elif t is UnaryOp:
            self._compile_expr(expr.operand, chunk)
            chunk.emit(UNARY, expr.op)

        elif t is Assign:
            self._compile_assign(expr, chunk)

        elif t is Call:
            self._compile_expr(expr.callee, chunk)
            for a in expr.args:
                self._compile_expr(a, chunk)
            chunk.emit(CALL, len(expr.args))

        elif t is Index:
            self._compile_expr(expr.obj, chunk)
            self._compile_expr(expr.idx, chunk)
            chunk.emit(INDEX_GET)

        elif t is Member:
            self._compile_expr(expr.obj, chunk)
            chunk.emit(MEMBER_GET, expr.attr)

        elif t is SafeMember:
            self._compile_expr(expr.obj, chunk)
            chunk.emit(SAFE_MEMBER, expr.attr)

        elif t is Lambda:
            body = expr.body if expr.is_block else Block(stmts=[ReturnStmt(value=expr.body)])
            fake_decl = FnDecl(name='<lambda>', params=expr.params, return_type=None, body=body)
            proto = self.compile_function(fake_decl)
            idx = chunk.add_const(proto)
            chunk.emit(MAKE_FUNCTION, idx)

        elif t is NewInstance:
            self._emit_load(expr.name, chunk)
            for a in expr.args:
                self._compile_expr(a, chunk)
            chunk.emit(NEW_INSTANCE, len(expr.args))

        elif t is StructCreate:
            field_names = list(expr.fields.keys())
            for fname in field_names:
                self._compile_expr(expr.fields[fname], chunk)
            chunk.emit(BUILD_STRUCT, (expr.name, field_names))

        else:
            raise Unsupported(f"expression type '{t.__name__}' is not supported by the VM")

    def _emit_load(self, name, chunk):
        if self._in_function():
            kind, idx = _resolve(self.func_stack[-1], name)
            if kind == 'local':
                chunk.emit(LOAD_LOCAL, idx)
                return
            if kind == 'upvalue':
                chunk.emit(LOAD_UPVALUE, idx)
                return
        chunk.emit(LOAD_NAME, name)

    def _emit_store(self, name, chunk):
        if self._in_function():
            kind, idx = _resolve(self.func_stack[-1], name)
            if kind == 'local':
                chunk.emit(STORE_LOCAL, idx)
                return
            if kind == 'upvalue':
                chunk.emit(STORE_UPVALUE, idx)
                return
        chunk.emit(STORE_NAME, name)

    def _compile_assign(self, expr: Assign, chunk: Chunk):
        target = expr.name

        if isinstance(target, Member):
            self._compile_expr(target.obj, chunk)
            if expr.op != '=':
                chunk.emit(DUP)
                chunk.emit(MEMBER_GET, target.attr)
                self._compile_expr(expr.value, chunk)
                chunk.emit(BINARY, expr.op[:-1])
            else:
                self._compile_expr(expr.value, chunk)
            chunk.emit(SET_MEMBER, target.attr)
            return

        if isinstance(target, Index):
            if expr.op != '=':
                raise Unsupported("compound assignment to an index target (a[i] += x) is not yet supported by the VM")
            self._compile_expr(target.obj, chunk)
            self._compile_expr(target.idx, chunk)
            self._compile_expr(expr.value, chunk)
            chunk.emit(SET_INDEX)
            return

        # Simple name target
        name = target
        if expr.op == '=':
            self._compile_expr(expr.value, chunk)
        else:
            self._emit_load(name, chunk)
            self._compile_expr(expr.value, chunk)
            chunk.emit(BINARY, expr.op[:-1])
        self._emit_store(name, chunk)


def compile_program(program: Program) -> Chunk:
    return Compiler().compile_program(program)
