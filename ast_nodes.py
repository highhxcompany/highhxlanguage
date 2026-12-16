"""
MX Language AST (Abstract Syntax Tree) Node Definitions  (v2.0)
"""

from dataclasses import dataclass, field
from typing import Optional, Any


# ─── Base ────────────────────────────────────────────────────────────────────

class Node:
    pass

class Stmt(Node):
    pass

class Expr(Node):
    pass


# ─── Expressions ─────────────────────────────────────────────────────────────

@dataclass
class IntLit(Expr):
    value: int

@dataclass
class FloatLit(Expr):
    value: float

@dataclass
class StringLit(Expr):
    value: str

@dataclass
class FStringLit(Expr):
    parts: list   # list of ('str', text) | ('expr', Expr)

@dataclass
class BoolLit(Expr):
    value: bool

@dataclass
class NullLit(Expr):
    pass

@dataclass
class Ident(Expr):
    name: str

@dataclass
class SelfExpr(Expr):
    pass

@dataclass
class SuperCall(Expr):
    args: list

@dataclass
class BinOp(Expr):
    op: str
    left: Expr
    right: Expr

@dataclass
class UnaryOp(Expr):
    op: str
    operand: Expr

@dataclass
class Ternary(Expr):
    cond: Expr
    then_expr: Expr
    else_expr: Expr

@dataclass
class Assign(Expr):
    name: object   # str | Member | Index
    op: str        # '=', '+=', '-=', '*=', '/=', '%='
    value: Expr

@dataclass
class Call(Expr):
    callee: Expr
    args: list

@dataclass
class Index(Expr):
    obj: Expr
    idx: Expr

@dataclass
class Member(Expr):
    obj: Expr
    attr: str

@dataclass
class SafeMember(Expr):
    obj: Expr
    attr: str

@dataclass
class ArrayLit(Expr):
    elements: list

@dataclass
class DictLit(Expr):
    pairs: list    # [(Expr key, Expr val)]

@dataclass
class RangeExpr(Expr):
    start: Expr
    end: Expr

@dataclass
class StructCreate(Expr):
    name: str
    fields: dict   # {field_name: Expr}

@dataclass
class NewInstance(Expr):
    name: str
    args: list

@dataclass
class Lambda(Expr):
    params: list   # [(name, type_hint)]
    body: object   # Expr (expr-bodied) or Block (block-bodied)
    is_block: bool = False


# ─── Statements ──────────────────────────────────────────────────────────────

@dataclass
class Program(Node):
    body: list     # list of Stmt

@dataclass
class VarDecl(Stmt):
    name: str
    type_hint: Optional[str]
    value: Optional[Expr]
    is_const: bool = False

@dataclass
class ExprStmt(Stmt):
    expr: Expr

@dataclass
class Block(Stmt):
    stmts: list

@dataclass
class IfStmt(Stmt):
    condition: Expr
    then_block: Block
    else_block: Optional[Node]  # Block or IfStmt

@dataclass
class WhileStmt(Stmt):
    condition: Expr
    body: Block

@dataclass
class ForStmt(Stmt):
    var: str
    iterable: Expr
    body: Block

@dataclass
class ReturnStmt(Stmt):
    value: Optional[Expr]

@dataclass
class BreakStmt(Stmt):
    pass

@dataclass
class ContinueStmt(Stmt):
    pass

@dataclass
class FnParam:
    name: str
    type_hint: Optional[str]
    default: Optional[Expr] = None

@dataclass
class FnDecl(Stmt):
    name: str
    params: list       # list of FnParam
    return_type: Optional[str]
    body: Block
    visibility: str = 'public'   # 'public' | 'private' | 'protected'
    is_final: bool = False

@dataclass
class StructDecl(Stmt):
    name: str
    fields: list       # [(name, type_hint)]

@dataclass
class ClassDecl(Stmt):
    name: str
    superclass: Optional[str]
    methods: list       # list of FnDecl (may include 'init')
    fields: list        # [(name, default Expr or None, visibility str)]
    is_final: bool = False

@dataclass
class ImportStmt(Stmt):
    module: str
    is_path: bool = False   # True if importing a local "file.mx" path

@dataclass
class TryStmt(Stmt):
    try_block: Block
    catch_var: Optional[str]
    catch_block: Optional[Block]
    finally_block: Optional[Block]

@dataclass
class ThrowStmt(Stmt):
    value: Expr

@dataclass
class MatchCase:
    pattern: Optional[Expr]   # None => default/wildcard
    body: Block
    guard: Optional[Expr] = None   # `case pattern if <guard>`

@dataclass
class MatchStmt(Stmt):
    subject: Expr
    cases: list   # list of MatchCase

@dataclass
class EnumVariant:
    name: str
    fields: list   # list of field names (str); empty => unit variant

@dataclass
class EnumDecl(Stmt):
    name: str
    variants: list   # list of EnumVariant

@dataclass
class EnumPattern(Expr):
    """Match pattern: `EnumName.Variant(bind1, bind2)` or `EnumName.Variant`."""
    enum_name: str
    variant_name: str
    binds: list   # list of str names to bind (empty for unit variants / no-capture)

@dataclass
class ArrayPattern(Expr):
    """Match pattern: `[a, b]` or `[a, b, ..rest]`."""
    names: list             # list of str
    rest_name: Optional[str] = None

@dataclass
class DictPattern(Expr):
    """Match pattern: `{name, age}` — binds by matching key/field name."""
    names: list             # list of str

@dataclass
class ArrayDestructureDecl(Stmt):
    names: list        # list of str
    value: Expr
    is_const: bool = False

@dataclass
class DictDestructureDecl(Stmt):
    names: list        # list of str (keys/fields pulled by matching name)
    value: Expr
    is_const: bool = False
