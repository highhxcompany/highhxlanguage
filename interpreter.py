"""
MX Language Interpreter  (v2.0)
Tree-walking interpreter that executes the AST directly.
"""

import math
import time as time_mod
import random as random_mod
import json as json_mod
import os
import sys
from ast_nodes import *
from lexer import Lexer
from parser import Parser


# ─── Runtime Values ───────────────────────────────────────────────────────────

class MXNull:
    def __repr__(self): return "null"
    def __bool__(self): return False
    def __eq__(self, other): return isinstance(other, MXNull)
    def __hash__(self): return hash(None)

class MXArray:
    def __init__(self, elements=None):
        self.elements = elements or []
    def __repr__(self):
        return "[" + ", ".join(_mx_repr(e) for e in self.elements) + "]"

class MXMap:
    def __init__(self, data=None):
        self.data = data or {}
    def __repr__(self):
        inner = ", ".join(f"{_mx_repr(k)}: {_mx_repr(v)}" for k, v in self.data.items())
        return "{" + inner + "}"

class MXStruct:
    def __init__(self, type_name, fields):
        self.type_name = type_name
        self.fields = fields
    def __repr__(self):
        fstr = ", ".join(f"{k}: {_mx_repr(v)}" for k, v in self.fields.items())
        return f"{self.type_name} {{ {fstr} }}"

class MXFunction:
    def __init__(self, decl: FnDecl, closure):
        self.decl = decl
        self.closure = closure
    def __repr__(self):
        return f"<fn {self.decl.name}>"

class MXBuiltin:
    def __init__(self, name, fn):
        self.name = name
        self.fn = fn
    def __repr__(self):
        return f"<builtin {self.name}>"

class MXClass:
    def __init__(self, name, superclass, methods, field_defaults, closure, is_final=False):
        self.name = name
        self.superclass = superclass          # MXClass | None
        self.methods = methods                # dict name -> FnDecl
        self.field_defaults = field_defaults   # [(name, Expr|None, visibility)]
        self.closure = closure
        self.is_final = is_final
    def __repr__(self):
        return f"<class {self.name}>"

class MXInstance:
    def __init__(self, klass: MXClass, fields: dict):
        self.klass = klass
        self.fields = fields
    def __repr__(self):
        fstr = ", ".join(f"{k}: {_mx_repr(v)}" for k, v in self.fields.items())
        return f"{self.klass.name} {{ {fstr} }}"

class MXEnumType:
    """A declared enum type: `enum Shape { Circle(radius), Empty }`."""
    def __init__(self, name, variants: dict):
        self.name = name
        self.variants = variants   # dict variant_name -> list of field names
        self._singletons = {}      # cache for zero-field ("unit") variants
    def __repr__(self):
        return f"<enum {self.name}>"

class MXEnumValue:
    """A constructed enum value: `Shape.Circle(5.0)` or `Shape.Empty`."""
    def __init__(self, enum_name, variant_name, fields: dict):
        self.enum_name = enum_name
        self.variant_name = variant_name
        self.fields = fields   # dict field_name -> value, in declared order
    def __repr__(self):
        if not self.fields:
            return f"{self.enum_name}.{self.variant_name}"
        inner = ", ".join(f"{k}: {_mx_repr(v)}" for k, v in self.fields.items())
        return f"{self.enum_name}.{self.variant_name}({inner})"
    def __eq__(self, other):
        return (isinstance(other, MXEnumValue) and self.enum_name == other.enum_name
                and self.variant_name == other.variant_name and self.fields == other.fields)
    def __hash__(self):
        return hash((self.enum_name, self.variant_name, tuple(self.fields.items())))


class MXModule:
    def __init__(self, name, members: dict):
        self.name = name
        self.members = members
    def __repr__(self):
        return f"<module {self.name}>"

class MXBoundMethod:
    def __init__(self, instance, owner: MXClass, decl: FnDecl):
        self.instance = instance
        self.owner = owner
        self.decl = decl
    def __repr__(self):
        return f"<bound method {self.owner.name}.{self.decl.name}>"


NULL = MXNull()


def _mx_repr(v):
    if isinstance(v, str):
        return f'"{v}"'
    return repr(v) if not hasattr(v, '__repr__') else v.__repr__()


# ─── Control Flow Signals ────────────────────────────────────────────────────

class ReturnSignal(Exception):
    def __init__(self, value): self.value = value

class BreakSignal(Exception): pass
class ContinueSignal(Exception): pass

class MXThrow(Exception):
    """Raised by `throw expr` — carries an MX runtime value, catchable by try/catch."""
    def __init__(self, value):
        self.value = value
        super().__init__(str(value))


class RuntimeError_(Exception):
    def __init__(self, msg):
        super().__init__(f"[Runtime Error] {msg}")
        self.msg = msg


# ─── Environment (Scoped Variable Store) ─────────────────────────────────────

class Env:
    __slots__ = ('vars', 'consts', 'parent')

    def __init__(self, parent=None):
        self.vars = {}
        self.consts = set()
        self.parent = parent

    def get(self, name: str):
        env = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise RuntimeError_(f"Undefined variable: '{name}'")

    def set(self, name: str, value, const=False):
        self.vars[name] = value
        if const:
            self.consts.add(name)

    def assign(self, name: str, value):
        env = self
        while env is not None:
            if name in env.vars:
                if name in env.consts:
                    raise RuntimeError_(f"Cannot reassign const '{name}'")
                env.vars[name] = value
                return
            env = env.parent
        raise RuntimeError_(f"Undefined variable: '{name}'")

    def child(self):
        return Env(parent=self)


# ─── Interpreter ─────────────────────────────────────────────────────────────

class Interpreter:
    def __init__(self, base_dir='.'):
        self.globals = Env()
        self.struct_defs = {}
        self.base_dir = base_dir
        self._imported = set()
        self._vm = None
        self._setup_builtins()

    # ── Builtins ─────────────────────────────────────────────────────────────

    def _setup_builtins(self):
        def mx_print(*args):
            print(*[self._to_str(a) for a in args])
            return NULL

        def mx_input(prompt=None):
            if prompt is not None and prompt is not NULL:
                return input(self._to_str(prompt))
            return input()

        def mx_len(obj):
            if isinstance(obj, MXArray): return len(obj.elements)
            if isinstance(obj, MXMap):   return len(obj.data)
            if isinstance(obj, str):     return len(obj)
            raise RuntimeError_(f"len() not supported on {self._typename(obj)}")

        def mx_type(obj):
            return self._typename(obj)

        def mx_int(v):
            try: return int(v)
            except Exception: raise RuntimeError_(f"Cannot convert {self._to_str(v)!r} to int")

        def mx_float(v):
            try: return float(v)
            except Exception: raise RuntimeError_(f"Cannot convert {self._to_str(v)!r} to float")

        def mx_str(v):
            return self._to_str(v)

        def mx_bool(v):
            return self._truthy(v)

        def mx_range(start, stop=None, step=1):
            if stop is None: start, stop = 0, start
            return MXArray(list(range(int(start), int(stop), int(step))))

        def mx_push(arr, val):
            if not isinstance(arr, MXArray): raise RuntimeError_("push() requires an array")
            arr.elements.append(val); return NULL

        def mx_pop(arr):
            if not isinstance(arr, MXArray): raise RuntimeError_("pop() requires an array")
            if not arr.elements: raise RuntimeError_("pop() on empty array")
            return arr.elements.pop()

        def mx_append(arr, val):
            mx_push(arr, val); return arr

        def mx_contains(coll, val):
            if isinstance(coll, MXArray): return val in coll.elements
            if isinstance(coll, MXMap):   return val in coll.data
            if isinstance(coll, str):     return str(val) in coll
            return False

        def mx_keys(obj):
            if isinstance(obj, MXStruct): return MXArray(list(obj.fields.keys()))
            if isinstance(obj, MXMap):    return MXArray(list(obj.data.keys()))
            if isinstance(obj, MXInstance): return MXArray(list(obj.fields.keys()))
            raise RuntimeError_("keys() requires a struct, map, or instance")

        def mx_sqrt(v):   return math.sqrt(float(v))
        def mx_abs(v):    return abs(v)
        def mx_max(*args):
            if len(args) == 1 and isinstance(args[0], MXArray):
                return max(args[0].elements)
            return max(args)
        def mx_min(*args):
            if len(args) == 1 and isinstance(args[0], MXArray):
                return min(args[0].elements)
            return min(args)
        def mx_floor(v):  return math.floor(float(v))
        def mx_ceil(v):   return math.ceil(float(v))
        def mx_round(v, n=0): return round(float(v), int(n))
        def mx_sum(arr):
            if not isinstance(arr, MXArray): raise RuntimeError_("sum() requires an array")
            return sum(arr.elements)

        def mx_assert(cond, msg="Assertion failed"):
            if not self._truthy(cond):
                raise MXThrow(self._to_str(msg))
            return NULL

        def mx_exit(code=0): sys.exit(int(code))

        def mx_dict(): return MXMap({})
        def mx_array(): return MXArray([])

        def mx_json_stringify(v, indent=None):
            return json_mod.dumps(self._to_pyvalue(v), indent=int(indent) if indent else None)

        def mx_json_parse(s):
            return self._from_pyvalue(json_mod.loads(s))

        def mx_read_file(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return f.read()
            except OSError as e:
                raise MXThrow(f"Cannot read file '{path}': {e}")

        def mx_write_file(path, content):
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(self._to_str(content))
                return NULL
            except OSError as e:
                raise MXThrow(f"Cannot write file '{path}': {e}")

        def mx_file_exists(path):
            return os.path.exists(path)

        builtins = {
            'print':       mx_print,
            'input':       mx_input,
            'len':         mx_len,
            'type':        mx_type,
            'int':         mx_int,
            'float':       mx_float,
            'str':         mx_str,
            'bool':        mx_bool,
            'range':       mx_range,
            'push':        mx_push,
            'pop':         mx_pop,
            'append':      mx_append,
            'contains':    mx_contains,
            'keys':        mx_keys,
            'sqrt':        mx_sqrt,
            'abs':         mx_abs,
            'max':         mx_max,
            'min':         mx_min,
            'floor':       mx_floor,
            'ceil':        mx_ceil,
            'round':       mx_round,
            'sum':         mx_sum,
            'assert':      mx_assert,
            'exit':        mx_exit,
            'dict':        mx_dict,
            'array':       mx_array,
            'json_stringify': mx_json_stringify,
            'json_parse':  mx_json_parse,
            'read_file':   mx_read_file,
            'write_file':  mx_write_file,
            'file_exists': mx_file_exists,
            'PI':          math.pi,
            'E':           math.e,
        }

        for name, fn in builtins.items():
            if callable(fn):
                self.globals.set(name, MXBuiltin(name, fn))
            else:
                self.globals.set(name, fn)

    # ── Execution Entry ───────────────────────────────────────────────────────

    def run(self, program: Program):
        self.exec_block_stmts(program.body, self.globals)

    def exec_stmt(self, stmt: Stmt, env: Env):
        kind = type(stmt)

        if kind is VarDecl:
            val = self.eval_expr(stmt.value, env) if stmt.value is not None else NULL
            if stmt.type_hint is not None and stmt.value is not None:
                self._check_type(val, stmt.type_hint, f"variable '{stmt.name}'")
            env.set(stmt.name, val, const=stmt.is_const)

        elif kind is ExprStmt:
            self.eval_expr(stmt.expr, env)

        elif kind is Block:
            self.exec_block_stmts(stmt.stmts, env.child())

        elif kind is IfStmt:
            cond = self.eval_expr(stmt.condition, env)
            if self._truthy(cond):
                self.exec_block_stmts(stmt.then_block.stmts, env.child())
            elif stmt.else_block:
                if isinstance(stmt.else_block, Block):
                    self.exec_block_stmts(stmt.else_block.stmts, env.child())
                else:
                    self.exec_stmt(stmt.else_block, env)

        elif kind is WhileStmt:
            while self._truthy(self.eval_expr(stmt.condition, env)):
                try:
                    self.exec_block_stmts(stmt.body.stmts, env.child())
                except BreakSignal:
                    break
                except ContinueSignal:
                    continue

        elif kind is ForStmt:
            iterable = self.eval_expr(stmt.iterable, env)
            for item in self._to_iter(iterable):
                loop_env = env.child()
                loop_env.set(stmt.var, item)
                try:
                    self.exec_block_stmts(stmt.body.stmts, loop_env)
                except BreakSignal:
                    break
                except ContinueSignal:
                    continue

        elif kind is FnDecl:
            env.set(stmt.name, MXFunction(decl=stmt, closure=env))

        elif kind is StructDecl:
            self.struct_defs[stmt.name] = stmt.fields
            env.set(stmt.name, stmt.name)

        elif kind is EnumDecl:
            variants = {v.name: v.fields for v in stmt.variants}
            env.set(stmt.name, MXEnumType(stmt.name, variants))

        elif kind is ArrayDestructureDecl:
            val = self.eval_expr(stmt.value, env)
            if not isinstance(val, MXArray):
                raise RuntimeError_(f"Cannot destructure {self._typename(val)} as an array")
            if len(val.elements) < len(stmt.names):
                raise RuntimeError_(
                    f"Array destructuring expected at least {len(stmt.names)} elements, got {len(val.elements)}")
            for name, elem in zip(stmt.names, val.elements):
                env.set(name, elem, const=stmt.is_const)

        elif kind is DictDestructureDecl:
            val = self.eval_expr(stmt.value, env)
            for name in stmt.names:
                if isinstance(val, MXMap):
                    v = val.data.get(name, NULL)
                elif isinstance(val, (MXStruct, MXInstance)):
                    v = val.fields.get(name, NULL)
                else:
                    raise RuntimeError_(f"Cannot destructure {self._typename(val)} by field name")
                env.set(name, v, const=stmt.is_const)

        elif kind is ClassDecl:
            self._exec_class_decl(stmt, env)

        elif kind is ReturnStmt:
            val = self.eval_expr(stmt.value, env) if stmt.value is not None else NULL
            raise ReturnSignal(val)

        elif kind is BreakStmt:
            raise BreakSignal()

        elif kind is ContinueStmt:
            raise ContinueSignal()

        elif kind is ImportStmt:
            self._import_module(stmt.module, env, stmt.is_path)

        elif kind is TryStmt:
            self._exec_try(stmt, env)

        elif kind is ThrowStmt:
            val = self.eval_expr(stmt.value, env)
            raise MXThrow(val)

        elif kind is MatchStmt:
            self._exec_match(stmt, env)

        else:
            raise RuntimeError_(f"Unknown statement type: {kind.__name__}")

    def exec_block_stmts(self, stmts, env: Env):
        for stmt in stmts:
            self.exec_stmt(stmt, env)

    def _exec_try(self, stmt: TryStmt, env: Env):
        try:
            try:
                self.exec_block_stmts(stmt.try_block.stmts, env.child())
            except (MXThrow, RuntimeError_) as e:
                if stmt.catch_block is not None:
                    value = e.value if isinstance(e, MXThrow) else e.msg
                    catch_env = env.child()
                    if stmt.catch_var:
                        catch_env.set(stmt.catch_var, value)
                    self.exec_block_stmts(stmt.catch_block.stmts, catch_env)
                else:
                    raise
        finally:
            if stmt.finally_block is not None:
                self.exec_block_stmts(stmt.finally_block.stmts, env.child())

    def _exec_match(self, stmt: MatchStmt, env: Env):
        subject = self.eval_expr(stmt.subject, env)
        for case in stmt.cases:
            if case.pattern is None:
                case_env = env.child()
            else:
                case_env = self._try_match_pattern(case.pattern, subject, env)
                if case_env is None:
                    continue
            if case.guard is not None and not self._truthy(self.eval_expr(case.guard, case_env)):
                continue
            self.exec_block_stmts(case.body.stmts, case_env)
            return
        if isinstance(subject, MXEnumValue):
            raise RuntimeError_(
                f"Non-exhaustive match: no case handles '{subject.enum_name}.{subject.variant_name}' "
                f"(add a case for it, or a 'default' branch)")

    def _try_match_pattern(self, pattern, subject, env: Env):
        """Attempt to match `pattern` against `subject`. Returns a fresh child
        Env with bindings applied if it matches, or None if it doesn't."""
        if isinstance(pattern, EnumPattern):
            if not (isinstance(subject, MXEnumValue) and subject.enum_name == pattern.enum_name
                    and subject.variant_name == pattern.variant_name):
                return None
            case_env = env.child()
            field_values = list(subject.fields.values())
            if pattern.binds and len(pattern.binds) != len(field_values):
                raise RuntimeError_(
                    f"Pattern '{pattern.enum_name}.{pattern.variant_name}' expects "
                    f"{len(field_values)} bind(s), got {len(pattern.binds)}")
            for bind_name, val in zip(pattern.binds, field_values):
                case_env.set(bind_name, val)
            return case_env

        if isinstance(pattern, ArrayPattern):
            if not isinstance(subject, MXArray):
                return None
            needed = len(pattern.names)
            if pattern.rest_name is None:
                if len(subject.elements) != needed:
                    return None
            elif len(subject.elements) < needed:
                return None
            case_env = env.child()
            for name, val in zip(pattern.names, subject.elements):
                case_env.set(name, val)
            if pattern.rest_name is not None:
                case_env.set(pattern.rest_name, MXArray(list(subject.elements[needed:])))
            return case_env

        if isinstance(pattern, DictPattern):
            if isinstance(subject, MXMap):
                source = subject.data
            elif isinstance(subject, (MXStruct, MXInstance)):
                source = subject.fields
            else:
                return None
            if not all(name in source for name in pattern.names):
                return None
            case_env = env.child()
            for name in pattern.names:
                case_env.set(name, source[name])
            return case_env

        # A bare identifier is a capturing binding (matches anything, binds
        # the subject to that name) — the common pattern-matching idiom for
        # `case x if <guard on x>`. Anything else is a value-equality check.
        if isinstance(pattern, Ident):
            case_env = env.child()
            case_env.set(pattern.name, subject)
            return case_env

        pat_val = self.eval_expr(pattern, env)
        if self._equals(subject, pat_val):
            return env.child()
        return None

    def _exec_class_decl(self, stmt: ClassDecl, env: Env):
        klass = self.build_class(stmt, env)
        env.set(stmt.name, klass)

    def build_class(self, stmt: ClassDecl, env: Env) -> 'MXClass':
        """Build (but don't bind) an MXClass from a ClassDecl. Shared with the VM."""
        superclass = None
        if stmt.superclass:
            superclass = env.get(stmt.superclass)
            if not isinstance(superclass, MXClass):
                raise RuntimeError_(f"'{stmt.superclass}' is not a class")
            if superclass.is_final:
                raise RuntimeError_(f"Cannot extend final class '{superclass.name}'")
        methods = {m.name: m for m in stmt.methods}
        if superclass is not None:
            for mname in methods:
                found = self._find_method(superclass, mname)
                if found and found[0].is_final:
                    raise RuntimeError_(
                        f"Cannot override final method '{mname}' from class '{found[1].name}'")
        return MXClass(name=stmt.name, superclass=superclass, methods=methods,
                        field_defaults=stmt.fields, closure=env, is_final=stmt.is_final)

    # ── Expression Evaluator ──────────────────────────────────────────────────

    def eval_expr(self, expr: Expr, env: Env):
        kind = type(expr)

        if kind is IntLit:    return expr.value
        if kind is FloatLit:  return expr.value
        if kind is StringLit: return expr.value
        if kind is BoolLit:   return expr.value
        if kind is NullLit:   return NULL

        if kind is FStringLit:
            out = []
            for tag, val in expr.parts:
                if tag == 'str':
                    out.append(val)
                else:
                    out.append(self._to_str(self.eval_expr(val, env)))
            return ''.join(out)

        if kind is Ident:
            return env.get(expr.name)

        if kind is SelfExpr:
            return env.get('self')

        if kind is SuperCall:
            return self._eval_super_call(expr, env)

        if kind is ArrayLit:
            result = []
            for elem in expr.elements:
                if isinstance(elem, RangeExpr):
                    s = int(self.eval_expr(elem.start, env))
                    e = int(self.eval_expr(elem.end, env))
                    result.extend(range(s, e))
                else:
                    result.append(self.eval_expr(elem, env))
            return MXArray(result)

        if kind is DictLit:
            data = {}
            for key_expr, val_expr in expr.pairs:
                key = self.eval_expr(key_expr, env)
                data[key] = self.eval_expr(val_expr, env)
            return MXMap(data)

        if kind is RangeExpr:
            s = int(self.eval_expr(expr.start, env))
            e = int(self.eval_expr(expr.end, env))
            return MXArray(list(range(s, e)))

        if kind is StructCreate:
            if expr.name not in self.struct_defs:
                raise RuntimeError_(f"Unknown struct type: '{expr.name}'")
            fields = {fname: self.eval_expr(fval, env) for fname, fval in expr.fields.items()}
            return MXStruct(type_name=expr.name, fields=fields)

        if kind is NewInstance:
            return self._eval_new_instance(expr, env)

        if kind is Lambda:
            body_block = expr.body if expr.is_block else Block(stmts=[ReturnStmt(value=expr.body)])
            decl = FnDecl(name='<lambda>', params=expr.params, return_type=None, body=body_block)
            return MXFunction(decl=decl, closure=env)

        if kind is Ternary:
            cond = self.eval_expr(expr.cond, env)
            return self.eval_expr(expr.then_expr, env) if self._truthy(cond) else self.eval_expr(expr.else_expr, env)

        if kind is BinOp:
            return self.eval_binop(expr, env)

        if kind is UnaryOp:
            val = self.eval_expr(expr.operand, env)
            return self.apply_unary(expr.op, val)

        if kind is Assign:
            return self.eval_assign(expr, env)

        if kind is Call:
            return self.eval_call(expr, env)

        if kind is Index:
            return self._eval_index(expr, env)

        if kind is Member:
            return self._eval_member(expr, env)

        if kind is SafeMember:
            obj = self.eval_expr(expr.obj, env)
            if isinstance(obj, MXNull):
                return NULL
            return self._member_get(obj, expr.attr, env)

        raise RuntimeError_(f"Unknown expression type: {kind.__name__}")

    def _eval_index(self, expr: Index, env: Env):
        obj = self.eval_expr(expr.obj, env)
        idx = self.eval_expr(expr.idx, env)
        return self.get_index(obj, idx)

    def get_index(self, obj, idx):
        """Evaluate `obj[idx]`. Shared with the VM."""
        if isinstance(obj, MXArray):
            if not isinstance(idx, int):
                raise RuntimeError_("Array index must be an integer")
            i = idx + len(obj.elements) if idx < 0 else idx
            if i < 0 or i >= len(obj.elements):
                raise RuntimeError_(f"Index {idx} out of bounds (size {len(obj.elements)})")
            return obj.elements[i]
        if isinstance(obj, MXMap):
            if idx not in obj.data:
                raise RuntimeError_(f"Key {self._to_str(idx)!r} not found in map")
            return obj.data[idx]
        if isinstance(obj, str):
            i = idx + len(obj) if idx < 0 else idx
            if i < 0 or i >= len(obj):
                raise RuntimeError_(f"Index {idx} out of bounds (size {len(obj)})")
            return obj[i]
        raise RuntimeError_(f"Cannot index into {self._typename(obj)}")

    def _eval_member(self, expr: Member, env: Env):
        obj = self.eval_expr(expr.obj, env)
        return self._member_get(obj, expr.attr, env)

    def _member_get(self, obj, attr: str, env: Env):
        if isinstance(obj, MXStruct):
            if attr not in obj.fields:
                raise RuntimeError_(f"Struct '{obj.type_name}' has no field '{attr}'")
            return obj.fields[attr]
        if isinstance(obj, MXInstance):
            if attr in obj.fields:
                owner = self._field_owner(obj.klass, attr) or obj.klass
                vis = self._field_visibility(owner, attr)
                if not self._access_allowed(env, owner, vis):
                    raise RuntimeError_(f"Field '{attr}' is {vis} in class '{owner.name}' and not accessible here")
                return obj.fields[attr]
            found = self._find_method(obj.klass, attr)
            if found:
                decl, owner = found
                if not self._access_allowed(env, owner, decl.visibility):
                    raise RuntimeError_(f"Method '{attr}' is {decl.visibility} in class '{owner.name}' and not accessible here")
                return MXBoundMethod(instance=obj, owner=owner, decl=decl)
            raise RuntimeError_(f"'{obj.klass.name}' has no attribute or method '{attr}'")
        if isinstance(obj, MXArray):
            return self._array_method(obj, attr, env)
        if isinstance(obj, MXMap):
            return self._map_method(obj, attr, env)
        if isinstance(obj, str):
            return self._str_method(obj, attr)
        if isinstance(obj, MXClass):
            if attr in obj.methods:
                return MXBoundMethod(instance=None, owner=obj, decl=obj.methods[attr])
            raise RuntimeError_(f"Class '{obj.name}' has no static member '{attr}'")
        if isinstance(obj, MXModule):
            if attr in obj.members:
                return obj.members[attr]
            raise RuntimeError_(f"Module '{obj.name}' has no member '{attr}'")
        if isinstance(obj, MXEnumType):
            if attr not in obj.variants:
                raise RuntimeError_(f"Enum '{obj.name}' has no variant '{attr}'")
            field_names = obj.variants[attr]
            if not field_names:
                if attr not in obj._singletons:
                    obj._singletons[attr] = MXEnumValue(obj.name, attr, {})
                return obj._singletons[attr]

            def _construct(*args, _obj=obj, _attr=attr, _field_names=field_names):
                if len(args) != len(_field_names):
                    raise RuntimeError_(
                        f"Variant '{_obj.name}.{_attr}' expects {len(_field_names)} field(s), got {len(args)}")
                return MXEnumValue(_obj.name, _attr, dict(zip(_field_names, args)))
            return MXBuiltin(f"{obj.name}.{attr}", _construct)
        raise RuntimeError_(f"Cannot access member '{attr}' on {self._typename(obj)}")

    def eval_binop(self, expr: BinOp, env: Env):
        if expr.op == 'and':
            left = self.eval_expr(expr.left, env)
            return left if not self._truthy(left) else self.eval_expr(expr.right, env)
        if expr.op == 'or':
            left = self.eval_expr(expr.left, env)
            return left if self._truthy(left) else self.eval_expr(expr.right, env)
        if expr.op == '??':
            left = self.eval_expr(expr.left, env)
            return self.eval_expr(expr.right, env) if isinstance(left, MXNull) else left

        left  = self.eval_expr(expr.left,  env)
        right = self.eval_expr(expr.right, env)
        return self.apply_binop(expr.op, left, right)

    def apply_binop(self, op, left, right):
        """Pure value-level binary operator application — no expr/env needed.
        Shared by the tree-walking interpreter and the bytecode VM."""
        if op == '+':
            if isinstance(left, str) or isinstance(right, str):
                return self._to_str(left) + self._to_str(right)
            if isinstance(left, MXArray) and isinstance(right, MXArray):
                return MXArray(left.elements + right.elements)
            if isinstance(left, MXMap) and isinstance(right, MXMap):
                merged = dict(left.data); merged.update(right.data)
                return MXMap(merged)
            return left + right
        if op == '-':   return left - right
        if op == '*':
            if isinstance(left, str) and isinstance(right, int):
                return left * right
            if isinstance(left, MXArray) and isinstance(right, int):
                return MXArray(left.elements * right)
            return left * right
        if op == '/':
            if right == 0: raise RuntimeError_("Division by zero")
            if isinstance(left, int) and isinstance(right, int):
                return left // right
            return left / right
        if op == '%':
            if right == 0: raise RuntimeError_("Modulo by zero")
            return left % right
        if op == '**':  return left ** right
        if op == '==':  return self._equals(left, right)
        if op == '!=':  return not self._equals(left, right)
        if op == '<':   return left < right
        if op == '>':   return left > right
        if op == '<=':  return left <= right
        if op == '>=':  return left >= right
        if op == '&':   return int(left) & int(right)
        if op == '|':   return int(left) | int(right)
        if op == '^':   return int(left) ^ int(right)
        if op == '<<':  return int(left) << int(right)
        if op == '>>':  return int(left) >> int(right)

        raise RuntimeError_(f"Unknown binary operator: {op}")

    def apply_unary(self, op, val):
        """Pure value-level unary operator application — shared with the VM."""
        if op == '-':   return -val
        if op == 'not': return not self._truthy(val)
        if op == '~':   return ~int(val)
        raise RuntimeError_(f"Unknown unary op: {op}")

    def eval_assign(self, expr: Assign, env: Env):
        if isinstance(expr.name, Member):
            obj = self.eval_expr(expr.name.obj, env)
            val = self._compute_assign_value(expr, env, lambda: self._eval_member(expr.name, env))
            return self.set_member(obj, expr.name.attr, val, env, allow_new=(expr.op == '='))

        if isinstance(expr.name, Index):
            obj = self.eval_expr(expr.name.obj, env)
            idx = self.eval_expr(expr.name.idx, env)
            val = self._compute_assign_value(expr, env, lambda: self._eval_index(expr.name, env))
            return self.set_index(obj, idx, val)

        name = expr.name
        if expr.op == '=':
            val = self.eval_expr(expr.value, env)
            env.assign(name, val)
            return val
        old = env.get(name)
        new_val = self.eval_expr(expr.value, env)
        result = self._apply_compound(old, new_val, expr.op)
        env.assign(name, result)
        return result

    def set_member(self, obj, attr, val, env, allow_new=True):
        """Assign `obj.attr = val`, honoring class visibility. Shared with the VM."""
        if isinstance(obj, MXStruct):
            if attr not in obj.fields and not allow_new:
                raise RuntimeError_(f"Struct '{obj.type_name}' has no field '{attr}'")
            obj.fields[attr] = val
            return val
        if isinstance(obj, MXInstance):
            owner = self._field_owner(obj.klass, attr)
            if owner is not None:
                vis = self._field_visibility(owner, attr)
                if not self._access_allowed(env, owner, vis):
                    raise RuntimeError_(f"Field '{attr}' is {vis} in class '{owner.name}' and not assignable here")
            obj.fields[attr] = val
            return val
        raise RuntimeError_("Cannot assign to member of this value")

    def set_index(self, obj, idx, val):
        """Assign `obj[idx] = val`. Shared with the VM."""
        if isinstance(obj, MXArray):
            i = int(idx)
            i = i + len(obj.elements) if i < 0 else i
            obj.elements[i] = val
            return val
        if isinstance(obj, MXMap):
            obj.data[idx] = val
            return val
        raise RuntimeError_("Cannot index-assign on this value")

    def _compute_assign_value(self, expr: Assign, env: Env, get_current):
        if expr.op == '=':
            return self.eval_expr(expr.value, env)
        old = get_current()
        new_val = self.eval_expr(expr.value, env)
        return self._apply_compound(old, new_val, expr.op)

    def _apply_compound(self, old, new_val, op):
        if op == '+=':
            if isinstance(old, str) or isinstance(new_val, str):
                return self._to_str(old) + self._to_str(new_val)
            if isinstance(old, MXArray) and isinstance(new_val, MXArray):
                return MXArray(old.elements + new_val.elements)
            return old + new_val
        if op == '-=': return old - new_val
        if op == '*=': return old * new_val
        if op == '/=':
            if new_val == 0: raise RuntimeError_("Division by zero")
            return old / new_val
        if op == '%=':
            if new_val == 0: raise RuntimeError_("Modulo by zero")
            return old % new_val
        raise RuntimeError_(f"Unknown compound operator: {op}")

    def eval_call(self, expr: Call, env: Env):
        callee = self.eval_expr(expr.callee, env)
        args = [self.eval_expr(a, env) for a in expr.args]
        return self._call(callee, args)

    def _call(self, callee, args):
        if isinstance(callee, MXBuiltin):
            try:
                return callee.fn(*args)
            except MXThrow:
                raise
            except RuntimeError_:
                raise
            except TypeError as e:
                raise RuntimeError_(f"Wrong arguments for builtin '{callee.name}': {e}")
        if isinstance(callee, MXFunction):
            fn_env = callee.closure.child()
            return self._invoke(callee.decl, fn_env, args)
        if isinstance(callee, MXBoundMethod):
            return self._call_method(callee.instance, callee.owner, callee.decl, args)
        if hasattr(callee, 'proto') and hasattr(callee, 'upvalues'):
            # A VMFunction (bytecode-compiled function/lambda) called from tree-walking
            # code (e.g. array.map(vm_lambda)). Lazily create a VM to run it.
            if self._vm is None:
                from vm import VM
                self._vm = VM(self)
            return self._vm.call_value(callee, args)
        if callable(callee):
            return callee(*args)
        raise RuntimeError_(f"'{self._to_str(callee)}' is not callable")

    def _invoke(self, decl: FnDecl, fn_env: Env, args):
        if len(args) > len(decl.params):
            raise RuntimeError_(f"Too many arguments in call to '{decl.name}' "
                                 f"(expected at most {len(decl.params)}, got {len(args)})")
        for i, param in enumerate(decl.params):
            if i < len(args):
                value = args[i]
                if param.type_hint is not None:
                    self._check_type(value, param.type_hint, f"argument '{param.name}' of '{decl.name}'")
                fn_env.set(param.name, value)
            elif param.default is not None:
                fn_env.set(param.name, self.eval_expr(param.default, fn_env))
            else:
                raise RuntimeError_(f"Missing argument '{param.name}' in call to '{decl.name}'")
        try:
            self.exec_block_stmts(decl.body.stmts, fn_env)
            result = NULL
        except ReturnSignal as ret:
            result = ret.value
        if decl.return_type is not None and decl.return_type != 'void':
            self._check_type(result, decl.return_type, f"return value of '{decl.name}'")
        return result

    # ── Classes ────────────────────────────────────────────────────────────

    def _field_owner(self, klass: MXClass, fname: str):
        cur = klass
        while cur is not None:
            for fn2, _default, _vis in cur.field_defaults:
                if fn2 == fname:
                    return cur
            cur = cur.superclass
        return None

    def _field_visibility(self, owner_klass: MXClass, fname: str) -> str:
        for fn2, _default, vis in owner_klass.field_defaults:
            if fn2 == fname:
                return vis
        return 'public'

    def _current_class(self, env: Env):
        cur = env
        while cur is not None:
            if '__class__' in cur.vars:
                return cur.vars['__class__']
            cur = cur.parent
        return None

    def _access_allowed(self, env: Env, owner_klass: MXClass, vis: str) -> bool:
        if vis == 'public':
            return True
        cur = self._current_class(env)
        if cur is None:
            return False
        if vis == 'private':
            return cur is owner_klass
        if vis == 'protected':
            c = cur
            while c is not None:
                if c is owner_klass:
                    return True
                c = c.superclass
            return False
        return True

    def _find_method(self, klass: MXClass, name: str):
        cur = klass
        while cur is not None:
            if name in cur.methods:
                return cur.methods[name], cur
            cur = cur.superclass
        return None

    def _call_method(self, instance, owner: MXClass, decl: FnDecl, args):
        fn_env = owner.closure.child()
        fn_env.set('self', instance)
        fn_env.set('__class__', owner)
        return self._invoke(decl, fn_env, args)

    def _eval_new_instance(self, expr: NewInstance, env: Env):
        klass = env.get(expr.name)
        if not isinstance(klass, MXClass):
            raise RuntimeError_(f"'{expr.name}' is not a class")
        args = [self.eval_expr(a, env) for a in expr.args]
        return self.instantiate(klass, args)

    def instantiate(self, klass: 'MXClass', args: list) -> 'MXInstance':
        """Build an instance of `klass` with already-evaluated constructor
        `args`, running its field defaults and `init` (if any). Shared with
        the VM's NEW_INSTANCE opcode."""
        chain = []
        cur = klass
        while cur is not None:
            chain.append(cur)
            cur = cur.superclass
        chain.reverse()
        fields = {}
        for c in chain:
            for fname, fdefault, _vis in c.field_defaults:
                fields[fname] = self.eval_expr(fdefault, c.closure) if fdefault is not None else NULL
        instance = MXInstance(klass=klass, fields=fields)
        found = self._find_method(klass, 'init')
        if found:
            decl, owner = found
            self._call_method(instance, owner, decl, args)
        elif args:
            raise RuntimeError_(f"Class '{klass.name}' has no constructor 'init' but was given arguments")
        return instance

    def _eval_super_call(self, expr: SuperCall, env: Env):
        self_inst = env.get('self')
        cur_class = env.get('__class__')
        if cur_class.superclass is None:
            raise RuntimeError_(f"'{cur_class.name}' has no superclass")
        args = [self.eval_expr(a, env) for a in expr.args]
        found = self._find_method(cur_class.superclass, 'init')
        if found:
            decl, owner = found
            self._call_method(self_inst, owner, decl, args)
        elif args:
            raise RuntimeError_(f"Superclass '{cur_class.superclass.name}' has no constructor 'init'")
        return NULL

    # ── Array, Map & String Methods ───────────────────────────────────────────

    def _array_method(self, arr: MXArray, method: str, env: Env):
        if method == 'length': return len(arr.elements)
        if method == 'push':
            return MXBuiltin('push', lambda v: (arr.elements.append(v), NULL)[1])
        if method == 'pop':
            return MXBuiltin('pop', lambda: arr.elements.pop() if arr.elements else NULL)
        if method == 'reverse':
            return MXBuiltin('reverse', lambda: (arr.elements.reverse(), arr)[1])
        if method == 'join':
            return MXBuiltin('join', lambda sep='': sep.join(self._to_str(e) for e in arr.elements))
        if method == 'slice':
            return MXBuiltin('slice', lambda s, e=None: MXArray(arr.elements[int(s):int(e) if e is not None else None]))
        if method == 'contains':
            return MXBuiltin('contains', lambda v: v in arr.elements)
        if method == 'first':
            return arr.elements[0] if arr.elements else NULL
        if method == 'last':
            return arr.elements[-1] if arr.elements else NULL
        if method in ('clone', 'copy'):
            return MXBuiltin('clone', lambda: MXArray(list(arr.elements)))
        if method == 'insert':
            return MXBuiltin('insert', lambda i, v: (arr.elements.insert(int(i), v), NULL)[1])
        if method == 'remove_at':
            return MXBuiltin('remove_at', lambda i: arr.elements.pop(int(i)))
        if method == 'index_of':
            return MXBuiltin('index_of', lambda v: arr.elements.index(v) if v in arr.elements else -1)
        if method == 'sum':
            return MXBuiltin('sum', lambda: sum(arr.elements))
        if method == 'map':
            return MXBuiltin('map', lambda fn: MXArray([self._call(fn, [e]) for e in arr.elements]))
        if method == 'filter':
            return MXBuiltin('filter', lambda fn: MXArray([e for e in arr.elements if self._truthy(self._call(fn, [e]))]))
        if method == 'reduce':
            def _reduce(fn, init=None):
                elems = arr.elements
                if init is None:
                    if not elems: raise RuntimeError_("reduce() on empty array with no initial value")
                    acc, rest = elems[0], elems[1:]
                else:
                    acc, rest = init, elems
                for e in rest:
                    acc = self._call(fn, [acc, e])
                return acc
            return MXBuiltin('reduce', _reduce)
        if method in ('for_each', 'each'):
            def _foreach(fn):
                for e in arr.elements: self._call(fn, [e])
                return NULL
            return MXBuiltin('for_each', _foreach)
        if method == 'find':
            def _find(fn):
                for e in arr.elements:
                    if self._truthy(self._call(fn, [e])): return e
                return NULL
            return MXBuiltin('find', _find)
        if method == 'sort':
            def _sort(key=None):
                if key is not None and key is not NULL:
                    arr.elements.sort(key=lambda e: self._call(key, [e]))
                else:
                    arr.elements.sort()
                return arr
            return MXBuiltin('sort', _sort)
        raise RuntimeError_(f"Array has no method '{method}'")

    def _map_method(self, m: MXMap, method: str, env: Env):
        if method == 'length': return len(m.data)
        if method == 'keys': return MXBuiltin('keys', lambda: MXArray(list(m.data.keys())))
        if method == 'values': return MXBuiltin('values', lambda: MXArray(list(m.data.values())))
        if method == 'items': return MXBuiltin('items', lambda: MXArray([MXArray([k, v]) for k, v in m.data.items()]))
        if method == 'get':
            return MXBuiltin('get', lambda k, d=NULL: m.data.get(k, d))
        if method == 'set':
            return MXBuiltin('set', lambda k, v: (m.data.__setitem__(k, v), NULL)[1])
        if method == 'has':
            return MXBuiltin('has', lambda k: k in m.data)
        if method in ('remove', 'delete'):
            return MXBuiltin('remove', lambda k: m.data.pop(k, NULL))
        if method == 'merge':
            def _merge(other):
                if not isinstance(other, MXMap): raise RuntimeError_("merge() requires a map")
                m.data.update(other.data); return m
            return MXBuiltin('merge', _merge)
        if method in ('clone', 'copy'):
            return MXBuiltin('clone', lambda: MXMap(dict(m.data)))
        raise RuntimeError_(f"Map has no method '{method}'")

    def _str_method(self, s: str, method: str):
        if method == 'length': return len(s)
        if method == 'upper':  return MXBuiltin('upper', lambda: s.upper())
        if method == 'lower':  return MXBuiltin('lower', lambda: s.lower())
        if method == 'split':  return MXBuiltin('split', lambda sep=' ': MXArray(s.split(sep)))
        if method == 'trim':   return MXBuiltin('trim', lambda: s.strip())
        if method == 'starts_with': return MXBuiltin('starts_with', lambda p: s.startswith(p))
        if method == 'ends_with':   return MXBuiltin('ends_with', lambda p: s.endswith(p))
        if method == 'contains':    return MXBuiltin('contains', lambda p: p in s)
        if method == 'replace':     return MXBuiltin('replace', lambda old, new: s.replace(old, new))
        if method == 'repeat':      return MXBuiltin('repeat', lambda n: s * int(n))
        if method == 'index_of':    return MXBuiltin('index_of', lambda p: s.find(p))
        if method == 'count':       return MXBuiltin('count', lambda p: s.count(p))
        if method == 'capitalize':  return MXBuiltin('capitalize', lambda: s.capitalize())
        if method == 'char_at':     return MXBuiltin('char_at', lambda i: s[int(i)] if 0 <= int(i) < len(s) else NULL)
        if method == 'is_empty':    return len(s) == 0
        if method == 'to_int':      return MXBuiltin('to_int', lambda: int(s))
        if method == 'to_float':    return MXBuiltin('to_float', lambda: float(s))
        raise RuntimeError_(f"String has no method '{method}'")

    # ── Type conversion helpers (MX <-> Python <-> JSON) ─────────────────────

    def _to_pyvalue(self, v):
        if isinstance(v, MXNull): return None
        if isinstance(v, MXArray): return [self._to_pyvalue(e) for e in v.elements]
        if isinstance(v, MXMap):  return {str(k): self._to_pyvalue(val) for k, val in v.data.items()}
        if isinstance(v, MXStruct): return {k: self._to_pyvalue(val) for k, val in v.fields.items()}
        if isinstance(v, MXInstance): return {k: self._to_pyvalue(val) for k, val in v.fields.items()}
        return v

    def _from_pyvalue(self, v):
        if v is None: return NULL
        if isinstance(v, list): return MXArray([self._from_pyvalue(e) for e in v])
        if isinstance(v, dict): return MXMap({k: self._from_pyvalue(val) for k, val in v.items()})
        return v

    # ── Utilities ─────────────────────────────────────────────────────────────

    def _check_type(self, value, type_hint, context):
        """Enforce a declared type hint (Java-style static-ish protection).
        Raises RuntimeError_ (catchable) on mismatch. `any`/None hints skip checking."""
        if type_hint is None or type_hint == 'any':
            return
        if type_hint.endswith('[]'):
            if not isinstance(value, MXArray):
                raise RuntimeError_(f"Type mismatch in {context}: expected array, got {self._typename(value)}")
            return
        if type_hint == 'int':
            if isinstance(value, bool) or not isinstance(value, int):
                raise RuntimeError_(f"Type mismatch in {context}: expected 'int', got {self._typename(value)} ({self._to_str(value)!r})")
        elif type_hint == 'float':
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise RuntimeError_(f"Type mismatch in {context}: expected 'float', got {self._typename(value)} ({self._to_str(value)!r})")
        elif type_hint == 'str':
            if not isinstance(value, str):
                raise RuntimeError_(f"Type mismatch in {context}: expected 'str', got {self._typename(value)} ({self._to_str(value)!r})")
        elif type_hint == 'bool':
            if not isinstance(value, bool):
                raise RuntimeError_(f"Type mismatch in {context}: expected 'bool', got {self._typename(value)} ({self._to_str(value)!r})")
        elif type_hint == 'void':
            return
        else:
            # Custom struct/class type name
            if isinstance(value, MXInstance):
                c = value.klass
                while c is not None:
                    if c.name == type_hint: return
                    c = c.superclass
                raise RuntimeError_(f"Type mismatch in {context}: expected '{type_hint}', got '{value.klass.name}'")
            if isinstance(value, MXStruct):
                if value.type_name != type_hint:
                    raise RuntimeError_(f"Type mismatch in {context}: expected '{type_hint}', got '{value.type_name}'")
                return
            # Unknown type hint (e.g. not yet defined) — skip silently rather than break execution
            return

    def _typename(self, obj) -> str:
        if isinstance(obj, bool): return 'bool'
        if isinstance(obj, int): return 'int'
        if isinstance(obj, float): return 'float'
        if isinstance(obj, str): return 'str'
        if isinstance(obj, MXNull): return 'null'
        if isinstance(obj, MXArray): return 'array'
        if isinstance(obj, MXMap): return 'map'
        if isinstance(obj, MXFunction): return 'fn'
        if isinstance(obj, MXBuiltin): return 'builtin'
        if isinstance(obj, MXStruct): return 'struct'
        if isinstance(obj, MXClass): return 'class'
        if isinstance(obj, MXInstance): return obj.klass.name
        if isinstance(obj, MXBoundMethod): return 'bound_method'
        if isinstance(obj, MXModule): return 'module'
        if isinstance(obj, MXEnumType): return 'enum'
        if isinstance(obj, MXEnumValue): return obj.enum_name
        return 'unknown'

    def _truthy(self, val) -> bool:
        if isinstance(val, MXNull): return False
        if isinstance(val, bool):   return val
        if isinstance(val, int):    return val != 0
        if isinstance(val, float):  return val != 0.0
        if isinstance(val, str):    return len(val) > 0
        if isinstance(val, MXArray):return len(val.elements) > 0
        if isinstance(val, MXMap):  return len(val.data) > 0
        return True

    def _equals(self, a, b) -> bool:
        if isinstance(a, MXNull) and isinstance(b, MXNull): return True
        if isinstance(a, MXNull) or isinstance(b, MXNull):  return False
        if isinstance(a, MXArray) and isinstance(b, MXArray):
            return len(a.elements) == len(b.elements) and all(
                self._equals(x, y) for x, y in zip(a.elements, b.elements))
        if isinstance(a, MXMap) and isinstance(b, MXMap):
            return a.data == b.data
        if isinstance(a, (int, float, bool)) and isinstance(b, (int, float, bool)):
            return a == b
        if type(a) != type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
            return False
        return a == b

    def _to_str(self, val) -> str:
        if isinstance(val, bool):    return 'true' if val else 'false'
        if isinstance(val, MXNull):  return 'null'
        if isinstance(val, MXArray): return repr(val)
        if isinstance(val, MXMap):   return repr(val)
        if isinstance(val, MXStruct):return repr(val)
        if isinstance(val, MXInstance): return repr(val)
        if isinstance(val, float):
            if val == int(val) and abs(val) < 1e16: return f"{val:.1f}"
            return str(val)
        return str(val)

    def _to_iter(self, val):
        if isinstance(val, MXArray): return val.elements
        if isinstance(val, MXMap):   return list(val.data.keys())
        if isinstance(val, str):     return list(val)
        if isinstance(val, range):   return list(val)
        raise RuntimeError_(f"Cannot iterate over {self._typename(val)}")

    # ── Module / Import System ────────────────────────────────────────────────

    def _import_module(self, name: str, env: Env, is_path: bool = False):
        if is_path:
            path = name if name.endswith('.mx') else f"{name}.mx"
            full_path = path if os.path.isabs(path) else os.path.join(self.base_dir, path)
            if not os.path.exists(full_path):
                raise RuntimeError_(f"Cannot find module file: '{path}'")
            if full_path in self._imported:
                return
            self._imported.add(full_path)
            with open(full_path, 'r', encoding='utf-8') as f:
                source = f.read()
            tokens = Lexer(source, full_path).tokenize()
            ast = Parser(tokens).parse()
            module_env = self.globals.child()
            self.exec_block_stmts(ast.body, module_env)
            for k, v in module_env.vars.items():
                env.set(k, v)
            return

        modules = {
            'math': {
                'PI': math.pi, 'E': math.e, 'TAU': math.tau, 'INF': math.inf,
                'sqrt':  MXBuiltin('sqrt',  lambda v: math.sqrt(float(v))),
                'sin':   MXBuiltin('sin',   lambda v: math.sin(float(v))),
                'cos':   MXBuiltin('cos',   lambda v: math.cos(float(v))),
                'tan':   MXBuiltin('tan',   lambda v: math.tan(float(v))),
                'log':   MXBuiltin('log',   lambda v, b=math.e: math.log(float(v), float(b))),
                'log2':  MXBuiltin('log2',  lambda v: math.log2(float(v))),
                'log10': MXBuiltin('log10', lambda v: math.log10(float(v))),
                'pow':   MXBuiltin('pow',   lambda b, e: float(b) ** float(e)),
                'floor': MXBuiltin('floor', lambda v: math.floor(float(v))),
                'ceil':  MXBuiltin('ceil',  lambda v: math.ceil(float(v))),
                'gcd':   MXBuiltin('gcd',   lambda a, b: math.gcd(int(a), int(b))),
                'factorial': MXBuiltin('factorial', lambda n: math.factorial(int(n))),
                'hypot': MXBuiltin('hypot', lambda a, b: math.hypot(float(a), float(b))),
            },
            'string': {
                'to_upper': MXBuiltin('to_upper', lambda s: s.upper()),
                'to_lower': MXBuiltin('to_lower', lambda s: s.lower()),
                'join':     MXBuiltin('join', lambda sep, arr: sep.join(self._to_str(e) for e in arr.elements)),
                'format':   MXBuiltin('format', lambda template, *args: template.format(*[self._to_str(a) for a in args])),
            },
            'random': {
                'random':      MXBuiltin('random', lambda: random_mod.random()),
                'randint':     MXBuiltin('randint', lambda a, b: random_mod.randint(int(a), int(b))),
                'choice':      MXBuiltin('choice', lambda arr: random_mod.choice(arr.elements)),
                'shuffle':     MXBuiltin('shuffle', lambda arr: (random_mod.shuffle(arr.elements), arr)[1]),
                'seed':        MXBuiltin('seed', lambda s: (random_mod.seed(s), NULL)[1]),
            },
            'time': {
                'now':   MXBuiltin('now', lambda: time_mod.time()),
                'sleep': MXBuiltin('sleep', lambda s: (time_mod.sleep(float(s)), NULL)[1]),
                'clock': MXBuiltin('clock', lambda: time_mod.perf_counter()),
            },
            'json': {
                'stringify': MXBuiltin('stringify', lambda v, indent=None: json_mod.dumps(
                    self._to_pyvalue(v), indent=int(indent) if indent else None)),
                'parse':     MXBuiltin('parse', lambda s: self._from_pyvalue(json_mod.loads(s))),
            },
            'os': {
                'file_exists': MXBuiltin('file_exists', lambda p: os.path.exists(p)),
                'list_dir':    MXBuiltin('list_dir', lambda p='.': MXArray(os.listdir(p))),
                'getenv':      MXBuiltin('getenv', lambda k, d=NULL: os.environ.get(k, None if d is NULL else d) or NULL),
                'cwd':         MXBuiltin('cwd', lambda: os.getcwd()),
            },
        }
        if name not in modules:
            raise RuntimeError_(f"Unknown module: '{name}'")
        for k, v in modules[name].items():
            env.set(k, v)
        env.set(name, MXModule(name, modules[name]))
