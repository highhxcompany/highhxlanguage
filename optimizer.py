"""
MX Language Optimizer  (v2.1)
A small ahead-of-time optimization pass applied to the AST before execution.

Currently implements:
  - Constant folding: literal-literal arithmetic/comparison/bitwise
    expressions are evaluated once at "compile" time instead of on every
    execution (relevant inside loops and hot functions).
  - Unary constant folding (-5, not true, ~0).
  - Dead-branch elimination for `if` statements whose condition folds to
    a literal boolean (e.g. `if true { ... }` keeps just the live branch).

The optimizer is deliberately conservative: it never folds anything that
could raise at runtime (e.g. division by zero) or that has side effects,
so it can never change program behavior — only when it executes.
"""

from ast_nodes import *

_ARITH_OPS = {
    '+': lambda a, b: a + b,
    '-': lambda a, b: a - b,
    '*': lambda a, b: a * b,
    '%': lambda a, b: a % b,
    '**': lambda a, b: a ** b,
    '==': lambda a, b: a == b,
    '!=': lambda a, b: a != b,
    '<':  lambda a, b: a < b,
    '>':  lambda a, b: a > b,
    '<=': lambda a, b: a <= b,
    '>=': lambda a, b: a >= b,
    '&':  lambda a, b: int(a) & int(b),
    '|':  lambda a, b: int(a) | int(b),
    '^':  lambda a, b: int(a) ^ int(b),
    '<<': lambda a, b: int(a) << int(b),
    '>>': lambda a, b: int(a) >> int(b),
}

_LITERAL_TYPES = (IntLit, FloatLit, BoolLit)


def _literal_value(node):
    if isinstance(node, _LITERAL_TYPES):
        return node.value
    return None


def _make_literal(value):
    if isinstance(value, bool):
        return BoolLit(value=value)
    if isinstance(value, int):
        return IntLit(value=value)
    if isinstance(value, float):
        return FloatLit(value=value)
    return None


def fold_expr(expr):
    """Recursively fold constant subexpressions. Returns a (possibly new) Expr."""
    if expr is None:
        return None

    if isinstance(expr, BinOp):
        left = fold_expr(expr.left)
        right = fold_expr(expr.right)
        expr = BinOp(op=expr.op, left=left, right=right)
        if expr.op in _ARITH_OPS and expr.op != '/' and expr.op != '%':
            lv, rv = _literal_value(left), _literal_value(right)
            if lv is not None and rv is not None:
                try:
                    folded = _ARITH_OPS[expr.op](lv, rv)
                except Exception:
                    return expr
                lit = _make_literal(folded)
                if lit is not None:
                    return lit
        return expr

    if isinstance(expr, UnaryOp):
        operand = fold_expr(expr.operand)
        expr = UnaryOp(op=expr.op, operand=operand)
        val = _literal_value(operand)
        if val is not None:
            try:
                if expr.op == '-':
                    lit = _make_literal(-val)
                elif expr.op == 'not':
                    lit = BoolLit(value=not val)
                elif expr.op == '~':
                    lit = IntLit(value=~int(val))
                else:
                    lit = None
            except Exception:
                lit = None
            if lit is not None:
                return lit
        return expr

    if isinstance(expr, Ternary):
        cond = fold_expr(expr.cond)
        then_e = fold_expr(expr.then_expr)
        else_e = fold_expr(expr.else_expr)
        if isinstance(cond, BoolLit):
            return then_e if cond.value else else_e
        return Ternary(cond=cond, then_expr=then_e, else_expr=else_e)

    if isinstance(expr, Call):
        return Call(callee=fold_expr(expr.callee), args=[fold_expr(a) for a in expr.args])

    if isinstance(expr, Index):
        return Index(obj=fold_expr(expr.obj), idx=fold_expr(expr.idx))

    if isinstance(expr, Member):
        return Member(obj=fold_expr(expr.obj), attr=expr.attr)

    if isinstance(expr, SafeMember):
        return SafeMember(obj=fold_expr(expr.obj), attr=expr.attr)

    if isinstance(expr, ArrayLit):
        return ArrayLit(elements=[fold_expr(e) for e in expr.elements])

    if isinstance(expr, DictLit):
        return DictLit(pairs=[(fold_expr(k), fold_expr(v)) for k, v in expr.pairs])

    if isinstance(expr, Assign):
        return Assign(name=expr.name, op=expr.op, value=fold_expr(expr.value))

    return expr


def fold_stmt(stmt):
    if stmt is None:
        return None

    if isinstance(stmt, ExprStmt):
        return ExprStmt(expr=fold_expr(stmt.expr))

    if isinstance(stmt, VarDecl):
        return VarDecl(name=stmt.name, type_hint=stmt.type_hint,
                        value=fold_expr(stmt.value), is_const=stmt.is_const)

    if isinstance(stmt, Block):
        return Block(stmts=[fold_stmt(s) for s in stmt.stmts])

    if isinstance(stmt, IfStmt):
        cond = fold_expr(stmt.condition)
        then_b = fold_stmt(stmt.then_block)
        else_b = fold_stmt(stmt.else_block) if stmt.else_block else None
        if isinstance(cond, BoolLit):
            return then_b if cond.value else (else_b if else_b is not None else Block(stmts=[]))
        return IfStmt(condition=cond, then_block=then_b, else_block=else_b)

    if isinstance(stmt, WhileStmt):
        return WhileStmt(condition=fold_expr(stmt.condition), body=fold_stmt(stmt.body))

    if isinstance(stmt, ForStmt):
        return ForStmt(var=stmt.var, iterable=fold_expr(stmt.iterable), body=fold_stmt(stmt.body))

    if isinstance(stmt, ReturnStmt):
        return ReturnStmt(value=fold_expr(stmt.value))

    if isinstance(stmt, ThrowStmt):
        return ThrowStmt(value=fold_expr(stmt.value))

    if isinstance(stmt, FnDecl):
        return FnDecl(name=stmt.name, params=stmt.params, return_type=stmt.return_type,
                       body=fold_stmt(stmt.body), visibility=stmt.visibility, is_final=stmt.is_final)

    if isinstance(stmt, TryStmt):
        return TryStmt(
            try_block=fold_stmt(stmt.try_block),
            catch_var=stmt.catch_var,
            catch_block=fold_stmt(stmt.catch_block) if stmt.catch_block else None,
            finally_block=fold_stmt(stmt.finally_block) if stmt.finally_block else None,
        )

    if isinstance(stmt, MatchStmt):
        return MatchStmt(
            subject=fold_expr(stmt.subject),
            cases=[MatchCase(pattern=fold_expr(c.pattern) if c.pattern else None,
                              body=fold_stmt(c.body),
                              guard=fold_expr(c.guard) if c.guard else None) for c in stmt.cases],
        )

    if isinstance(stmt, ClassDecl):
        folded_methods = [fold_stmt(m) for m in stmt.methods]
        folded_fields = [(n, fold_expr(d) if d is not None else None, v) for n, d, v in stmt.fields]
        return ClassDecl(name=stmt.name, superclass=stmt.superclass, methods=folded_methods,
                          fields=folded_fields, is_final=stmt.is_final)

    return stmt


def optimize(program: Program) -> Program:
    """Entry point: run all optimization passes over a parsed Program."""
    return Program(body=[fold_stmt(s) for s in program.body])
