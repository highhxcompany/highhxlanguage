"""
MX Language Static Type Checker  (v3.1, best-effort, experimental)

Walks the AST *without executing it* and reports likely type errors —
similar in spirit to `mypy`, but deliberately narrow in scope: MX has no
full type-inference engine, so this checker only flags mismatches it can
prove from literals and declared type hints alone. It is conservative by
design: when it can't prove something is wrong, it says nothing, rather
than risk false positives on dynamic code.

What it catches:
  - `let x: T = <literal>` where the literal's type doesn't satisfy T
  - calling a locally-declared `fn` with the wrong number of positional
    arguments (no defaults to cover the gap)
  - passing a literal argument whose type conflicts with a declared
    parameter type hint
  - `return <literal>` that conflicts with the function's declared
    return type

What it deliberately does NOT do (out of scope for this pass):
  - Full Hindley-Milner style inference of non-literal expressions
  - Cross-function return-type propagation through arbitrary call chains
  - Generic types / type parameters
  - Anything inside classes (self.* fields are dynamic; left unchecked)

Run with `mx --check script.mx`. This never blocks execution — it's a
separate, read-only analysis pass you run instead of (or before) `mx
script.mx`.
"""

from ast_nodes import *


class TypeIssue:
    __slots__ = ('message', 'context')

    def __init__(self, message, context=""):
        self.message = message
        self.context = context

    def __str__(self):
        return f"{self.message}" + (f"  (in {self.context})" if self.context else "")


_LITERAL_TYPE_OF = {
    IntLit: 'int',
    FloatLit: 'float',
    StringLit: 'str',
    BoolLit: 'bool',
}


def _literal_static_type(expr):
    """Return the statically-known type name of a literal expr, or None if
    the expression isn't a literal we can reason about."""
    t = type(expr)
    if t in _LITERAL_TYPE_OF:
        return _LITERAL_TYPE_OF[t]
    if t is NullLit:
        return 'null'
    if t is ArrayLit:
        return 'array'
    if t is DictLit:
        return 'map'
    return None


def _hint_satisfied_by(hint, static_type):
    """Best-effort compatibility check between a declared type hint and a
    statically-known literal type. Returns True (ok), False (mismatch), or
    None (can't tell — hint or type isn't one we reason about)."""
    if hint is None or hint == 'any' or static_type is None:
        return None
    if hint.endswith('[]'):
        return True if static_type == 'array' else None
    if hint == 'float':
        return static_type in ('int', 'float')
    if hint in ('int', 'str', 'bool', 'null'):
        return static_type == hint
    # Custom struct/class/enum type hints — not literal-checkable here.
    return None


class TypeChecker:
    def __init__(self):
        self.issues = []
        # function_name -> (list_of_param_specs, return_type)
        self.functions = {}
        # enum_name -> set of variant names
        self.enums = {}

    def check(self, program: Program):
        self._collect_functions(program.body)
        self._collect_enums(program.body)
        for stmt in program.body:
            self._check_stmt(stmt, context="<module>")
        return self.issues

    def _collect_functions(self, stmts):
        for stmt in stmts:
            if isinstance(stmt, FnDecl):
                self.functions[stmt.name] = (stmt.params, stmt.return_type)
                self._collect_functions(stmt.body.stmts)
            elif isinstance(stmt, ClassDecl):
                # Methods are dynamically dispatched — out of scope for this pass.
                continue

    def _collect_enums(self, stmts):
        for stmt in stmts:
            if isinstance(stmt, EnumDecl):
                self.enums[stmt.name] = {v.name for v in stmt.variants}
            elif isinstance(stmt, FnDecl):
                self._collect_enums(stmt.body.stmts)

    def _check_stmt(self, stmt, context):
        t = type(stmt)

        if t is VarDecl:
            if stmt.value is not None:
                static_type = _literal_static_type(stmt.value)
                ok = _hint_satisfied_by(stmt.type_hint, static_type)
                if ok is False:
                    self.issues.append(TypeIssue(
                        f"variable '{stmt.name}' declared as '{stmt.type_hint}' "
                        f"but assigned a literal of type '{static_type}'", context))
                self._check_expr(stmt.value, context)

        elif t is ExprStmt:
            self._check_expr(stmt.expr, context)

        elif t is Block:
            for s in stmt.stmts:
                self._check_stmt(s, context)

        elif t is IfStmt:
            self._check_expr(stmt.condition, context)
            self._check_stmt(stmt.then_block, context)
            if stmt.else_block:
                self._check_stmt(stmt.else_block, context)

        elif t is WhileStmt:
            self._check_expr(stmt.condition, context)
            self._check_stmt(stmt.body, context)

        elif t is ForStmt:
            self._check_expr(stmt.iterable, context)
            self._check_stmt(stmt.body, context)

        elif t is ReturnStmt:
            if stmt.value is not None:
                self._check_expr(stmt.value, context)
                if context in self.functions:
                    _, ret_type = self.functions[context]
                    static_type = _literal_static_type(stmt.value)
                    ok = _hint_satisfied_by(ret_type, static_type)
                    if ok is False:
                        self.issues.append(TypeIssue(
                            f"function '{context}' declares return type '{ret_type}' "
                            f"but returns a literal of type '{static_type}'", context))

        elif t is FnDecl:
            for s in stmt.body.stmts:
                self._check_stmt(s, stmt.name)

        elif t is TryStmt:
            self._check_stmt(stmt.try_block, context)
            if stmt.catch_block:
                self._check_stmt(stmt.catch_block, context)
            if stmt.finally_block:
                self._check_stmt(stmt.finally_block, context)

        elif t is ThrowStmt:
            self._check_expr(stmt.value, context)

        elif t is MatchStmt:
            self._check_expr(stmt.subject, context)
            has_default = False
            enum_name = None
            handled_variants = set()
            for case in stmt.cases:
                self._check_stmt(case.body, context)
                if case.pattern is None:
                    has_default = True
                elif isinstance(case.pattern, EnumPattern):
                    enum_name = case.pattern.enum_name
                    handled_variants.add(case.pattern.variant_name)
            if not has_default and enum_name is not None and enum_name in self.enums:
                missing = self.enums[enum_name] - handled_variants
                if missing:
                    self.issues.append(TypeIssue(
                        f"match on enum '{enum_name}' is non-exhaustive; "
                        f"missing variant(s): {', '.join(sorted(missing))}", context))

        # ClassDecl / StructDecl / EnumDecl / ImportStmt / Break / Continue:
        # nothing statically checkable here in this pass.

    def _check_expr(self, expr, context):
        t = type(expr)

        if t is Call:
            self._check_call(expr, context)
            for a in expr.args:
                self._check_expr(a, context)

        elif t is BinOp:
            self._check_expr(expr.left, context)
            self._check_expr(expr.right, context)

        elif t is UnaryOp:
            self._check_expr(expr.operand, context)

        elif t is Ternary:
            self._check_expr(expr.cond, context)
            self._check_expr(expr.then_expr, context)
            self._check_expr(expr.else_expr, context)

        elif t is Assign:
            self._check_expr(expr.value, context)

        elif t is Index:
            self._check_expr(expr.obj, context)
            self._check_expr(expr.idx, context)

        elif t is Member or t is SafeMember:
            self._check_expr(expr.obj, context)

        elif t is ArrayLit:
            for e in expr.elements:
                self._check_expr(e, context)

        elif t is DictLit:
            for k, v in expr.pairs:
                self._check_expr(v, context)

        # Literals / Ident / Lambda / etc: nothing to check statically here.

    def _check_call(self, expr: Call, context):
        if not isinstance(expr.callee, Ident):
            return
        name = expr.callee.name
        if name not in self.functions:
            return   # builtin, imported, or otherwise not locally declared — skip
        params, _ret_type = self.functions[name]
        required = sum(1 for p in params if p.default is None)
        if len(expr.args) < required or len(expr.args) > len(params):
            self.issues.append(TypeIssue(
                f"'{name}' called with {len(expr.args)} argument(s), "
                f"expected {required}"
                + ("" if required == len(params) else f" to {len(params)}"), context))
            return
        for arg, param in zip(expr.args, params):
            if param.type_hint is None:
                continue
            static_type = _literal_static_type(arg)
            ok = _hint_satisfied_by(param.type_hint, static_type)
            if ok is False:
                self.issues.append(TypeIssue(
                    f"argument '{param.name}' of '{name}' expects '{param.type_hint}' "
                    f"but got a literal of type '{static_type}'", context))


def check_program(program: Program):
    """Returns a list of TypeIssue. Empty list means no issues found
    (which does NOT guarantee the program is type-correct — see module
    docstring for the checker's scope)."""
    return TypeChecker().check(program)
