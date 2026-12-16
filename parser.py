"""
MX Language Parser  (v2.0)
Recursive-descent / Pratt-style parser: token stream → AST.
"""

from lexer import Token, TokenType, Lexer
from ast_nodes import *


class ParseError(Exception):
    def __init__(self, msg, token):
        line = token.line if token else '?'
        col  = token.col  if token else '?'
        super().__init__(f"[Parse Error] Line {line}, Col {col}: {msg}")
        self.line = line
        self.col = col


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    # ── Helpers ──────────────────────────────────────────────────────────────

    def peek(self, offset=0) -> Token:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]  # EOF

    def current(self) -> Token:
        return self.peek(0)

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def check(self, *types: TokenType) -> bool:
        return self.current().type in types

    def match(self, *types: TokenType) -> bool:
        if self.check(*types):
            self.advance()
            return True
        return False

    def expect(self, ttype: TokenType, msg: str = None) -> Token:
        if self.current().type != ttype:
            raise ParseError(
                msg or f"Expected {ttype.name}, got {self.current().type.name} ({self.current().value!r})",
                self.current()
            )
        return self.advance()

    def skip_semis(self):
        while self.check(TokenType.SEMICOLON):
            self.advance()

    def error(self, msg):
        raise ParseError(msg, self.current())

    # ── Entry Point ──────────────────────────────────────────────────────────

    def parse(self) -> Program:
        stmts = []
        self.skip_semis()
        while not self.check(TokenType.EOF):
            stmts.append(self.parse_stmt())
            self.skip_semis()
        return Program(body=stmts)

    # ── Statements ───────────────────────────────────────────────────────────

    def parse_stmt(self) -> Stmt:
        tok = self.current()

        if tok.type == TokenType.FN:
            return self.parse_fn_decl()
        if tok.type == TokenType.STRUCT:
            return self.parse_struct_decl()
        if tok.type == TokenType.ENUM:
            return self.parse_enum_decl()
        if tok.type == TokenType.CLASS:
            return self.parse_class_decl()
        if tok.type == TokenType.FINAL and self.peek(1).type == TokenType.CLASS:
            self.advance()
            decl = self.parse_class_decl()
            decl.is_final = True
            return decl
        if tok.type in (TokenType.LET, TokenType.CONST):
            return self.parse_var_decl()
        if tok.type == TokenType.IF:
            return self.parse_if()
        if tok.type == TokenType.WHILE:
            return self.parse_while()
        if tok.type == TokenType.FOR:
            return self.parse_for()
        if tok.type == TokenType.RETURN:
            return self.parse_return()
        if tok.type == TokenType.BREAK:
            self.advance(); self.skip_semis()
            return BreakStmt()
        if tok.type == TokenType.CONTINUE:
            self.advance(); self.skip_semis()
            return ContinueStmt()
        if tok.type == TokenType.IMPORT:
            return self.parse_import()
        if tok.type == TokenType.TRY:
            return self.parse_try()
        if tok.type == TokenType.THROW:
            return self.parse_throw()
        if tok.type == TokenType.MATCH:
            return self.parse_match()
        if tok.type == TokenType.LBRACE:
            return self.parse_block()

        expr = self.parse_expr()
        self.skip_semis()
        return ExprStmt(expr=expr)

    def parse_block(self) -> Block:
        self.expect(TokenType.LBRACE, "Expected '{'")
        stmts = []
        self.skip_semis()
        while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
            stmts.append(self.parse_stmt())
            self.skip_semis()
        self.expect(TokenType.RBRACE, "Expected '}'")
        return Block(stmts=stmts)

    def parse_var_decl(self):
        is_const = self.current().type == TokenType.CONST
        self.advance()

        if self.check(TokenType.LBRACKET):
            self.advance()
            names = []
            while not self.check(TokenType.RBRACKET) and not self.check(TokenType.EOF):
                names.append(self.expect(TokenType.IDENT, "Expected identifier in destructuring pattern").value)
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RBRACKET)
            self.expect(TokenType.ASSIGN, "Expected '=' after array destructuring pattern")
            value = self.parse_expr()
            self.skip_semis()
            return ArrayDestructureDecl(names=names, value=value, is_const=is_const)

        if self.check(TokenType.LBRACE):
            self.advance()
            names = []
            while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
                names.append(self.expect(TokenType.IDENT, "Expected identifier in destructuring pattern").value)
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RBRACE)
            self.expect(TokenType.ASSIGN, "Expected '=' after object destructuring pattern")
            value = self.parse_expr()
            self.skip_semis()
            return DictDestructureDecl(names=names, value=value, is_const=is_const)

        name = self.expect(TokenType.IDENT, "Expected variable name").value
        type_hint = None
        if self.match(TokenType.COLON):
            type_hint = self.parse_type_hint()
        value = None
        if self.match(TokenType.ASSIGN):
            value = self.parse_expr()
        self.skip_semis()
        return VarDecl(name=name, type_hint=type_hint, value=value, is_const=is_const)

    def parse_enum_decl(self) -> EnumDecl:
        self.expect(TokenType.ENUM)
        name = self.expect(TokenType.IDENT).value
        self.expect(TokenType.LBRACE)
        variants = []
        self.skip_semis()
        while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
            vname = self.expect(TokenType.IDENT, "Expected variant name").value
            fields = []
            if self.match(TokenType.LPAREN):
                while not self.check(TokenType.RPAREN) and not self.check(TokenType.EOF):
                    fields.append(self.expect(TokenType.IDENT, "Expected field name").value)
                    if not self.match(TokenType.COMMA):
                        break
                self.expect(TokenType.RPAREN)
            variants.append(EnumVariant(name=vname, fields=fields))
            if not self.match(TokenType.COMMA):
                self.skip_semis()
        self.expect(TokenType.RBRACE)
        return EnumDecl(name=name, variants=variants)

    def parse_type_hint(self) -> str:
        type_tokens = {
            TokenType.TYPE_INT, TokenType.TYPE_FLOAT,
            TokenType.TYPE_STR, TokenType.TYPE_BOOL,
            TokenType.TYPE_VOID, TokenType.TYPE_ANY, TokenType.IDENT,
        }
        if self.current().type in type_tokens:
            name = self.advance().value
            if self.check(TokenType.LBRACKET):
                self.advance()
                self.expect(TokenType.RBRACKET)
                return f"{name}[]"
            return name
        self.error(f"Expected type, got {self.current().value!r}")

    def parse_fn_decl(self) -> FnDecl:
        self.expect(TokenType.FN)
        name = self.expect(TokenType.IDENT, "Expected function name").value
        return self._parse_fn_rest(name)

    def _parse_fn_rest(self, name) -> FnDecl:
        self.expect(TokenType.LPAREN)
        params = []
        while not self.check(TokenType.RPAREN) and not self.check(TokenType.EOF):
            if self.check(TokenType.SELF):
                self.advance()
                if not self.match(TokenType.COMMA):
                    break
                continue
            pname = self.expect(TokenType.IDENT, "Expected parameter name").value
            ptype = None
            if self.match(TokenType.COLON):
                ptype = self.parse_type_hint()
            default = None
            if self.match(TokenType.ASSIGN):
                default = self.parse_expr()
            params.append(FnParam(name=pname, type_hint=ptype, default=default))
            if not self.match(TokenType.COMMA):
                break
        self.expect(TokenType.RPAREN)
        ret_type = None
        if self.match(TokenType.ARROW):
            ret_type = self.parse_type_hint()
        body = self.parse_block()
        return FnDecl(name=name, params=params, return_type=ret_type, body=body)

    def parse_struct_decl(self) -> StructDecl:
        self.expect(TokenType.STRUCT)
        name = self.expect(TokenType.IDENT).value
        self.expect(TokenType.LBRACE)
        fields = []
        self.skip_semis()
        while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
            fname = self.expect(TokenType.IDENT).value
            self.expect(TokenType.COLON)
            ftype = self.parse_type_hint()
            fields.append((fname, ftype))
            self.skip_semis()
            if not self.match(TokenType.COMMA):
                self.skip_semis()
        self.expect(TokenType.RBRACE)
        return StructDecl(name=name, fields=fields)

    def parse_class_decl(self) -> ClassDecl:
        self.expect(TokenType.CLASS)
        name = self.expect(TokenType.IDENT).value
        superclass = None
        if self.match(TokenType.EXTENDS):
            superclass = self.expect(TokenType.IDENT).value
        self.expect(TokenType.LBRACE)
        methods = []
        fields = []
        self.skip_semis()
        while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
            visibility = 'public'
            is_final = False
            while self.check(TokenType.PUBLIC, TokenType.PRIVATE, TokenType.PROTECTED, TokenType.FINAL):
                mod = self.advance()
                if mod.type == TokenType.PUBLIC:    visibility = 'public'
                elif mod.type == TokenType.PRIVATE:  visibility = 'private'
                elif mod.type == TokenType.PROTECTED: visibility = 'protected'
                elif mod.type == TokenType.FINAL:    is_final = True

            if self.check(TokenType.FN):
                self.advance()
                mname = self.expect(TokenType.IDENT, "Expected method name").value
                fn_decl = self._parse_fn_rest(mname)
                fn_decl.visibility = visibility
                fn_decl.is_final = is_final
                methods.append(fn_decl)
            elif self.check(TokenType.LET, TokenType.CONST):
                self.advance()
                fname = self.expect(TokenType.IDENT).value
                ftype = None
                if self.match(TokenType.COLON):
                    ftype = self.parse_type_hint()
                default = None
                if self.match(TokenType.ASSIGN):
                    default = self.parse_expr()
                fields.append((fname, default, visibility))
                self.skip_semis()
            else:
                self.error(f"Unexpected token in class body: {self.current().type.name}")
            self.skip_semis()
        self.expect(TokenType.RBRACE)
        return ClassDecl(name=name, superclass=superclass, methods=methods, fields=fields)

    def parse_if(self) -> IfStmt:
        self.expect(TokenType.IF)
        cond = self.parse_expr()
        then_blk = self.parse_block()
        else_blk = None
        if self.match(TokenType.ELSE):
            if self.check(TokenType.IF):
                else_blk = self.parse_if()
            else:
                else_blk = self.parse_block()
        return IfStmt(condition=cond, then_block=then_blk, else_block=else_blk)

    def parse_while(self) -> WhileStmt:
        self.expect(TokenType.WHILE)
        cond = self.parse_expr()
        body = self.parse_block()
        return WhileStmt(condition=cond, body=body)

    def parse_for(self) -> ForStmt:
        self.expect(TokenType.FOR)
        var = self.expect(TokenType.IDENT).value
        self.expect(TokenType.IN, "Expected 'in'")
        iterable = self.parse_expr()
        body = self.parse_block()
        return ForStmt(var=var, iterable=iterable, body=body)

    def parse_return(self) -> ReturnStmt:
        self.expect(TokenType.RETURN)
        value = None
        if not self.check(TokenType.SEMICOLON, TokenType.RBRACE, TokenType.EOF):
            value = self.parse_expr()
        self.skip_semis()
        return ReturnStmt(value=value)

    def parse_import(self) -> ImportStmt:
        self.expect(TokenType.IMPORT)
        if self.check(TokenType.STRING_LIT):
            path = self.advance().value
            self.skip_semis()
            return ImportStmt(module=path, is_path=True)
        module = self.expect(TokenType.IDENT).value
        self.skip_semis()
        return ImportStmt(module=module, is_path=False)

    def parse_try(self) -> TryStmt:
        self.expect(TokenType.TRY)
        try_block = self.parse_block()
        catch_var = None
        catch_block = None
        finally_block = None
        if self.match(TokenType.CATCH):
            if self.match(TokenType.LPAREN):
                catch_var = self.expect(TokenType.IDENT).value
                self.expect(TokenType.RPAREN)
            catch_block = self.parse_block()
        if self.match(TokenType.FINALLY):
            finally_block = self.parse_block()
        return TryStmt(try_block=try_block, catch_var=catch_var,
                        catch_block=catch_block, finally_block=finally_block)

    def parse_throw(self) -> ThrowStmt:
        self.expect(TokenType.THROW)
        value = self.parse_expr()
        self.skip_semis()
        return ThrowStmt(value=value)

    def parse_match(self) -> MatchStmt:
        self.expect(TokenType.MATCH)
        subject = self.parse_expr()
        self.expect(TokenType.LBRACE)
        cases = []
        self.skip_semis()
        while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
            if self.match(TokenType.CASE):
                pattern = self._parse_match_pattern()
                guard = None
                if self.match(TokenType.IF):
                    guard = self.parse_expr()
                body = self.parse_block()
                cases.append(MatchCase(pattern=pattern, body=body, guard=guard))
            elif self.match(TokenType.DEFAULT):
                body = self.parse_block()
                cases.append(MatchCase(pattern=None, body=body))
            else:
                self.error("Expected 'case' or 'default' in match block")
            self.skip_semis()
        self.expect(TokenType.RBRACE)
        return MatchStmt(subject=subject, cases=cases)

    def _parse_match_pattern(self) -> Expr:
        # Array pattern: `[a, b]` or `[a, b, ..rest]`
        if self.check(TokenType.LBRACKET):
            self.advance()
            names = []
            rest_name = None
            while not self.check(TokenType.RBRACKET) and not self.check(TokenType.EOF):
                if self.check(TokenType.DOTDOT):
                    self.advance()
                    rest_name = self.expect(TokenType.IDENT, "Expected rest-binding name after '..'").value
                    break
                names.append(self.expect(TokenType.IDENT, "Expected identifier in array pattern").value)
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RBRACKET)
            return ArrayPattern(names=names, rest_name=rest_name)

        # Dict pattern: `{name, age}`
        if self.check(TokenType.LBRACE):
            self.advance()
            names = []
            while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
                names.append(self.expect(TokenType.IDENT, "Expected identifier in object pattern").value)
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RBRACE)
            return DictPattern(names=names)

        # Enum variant pattern: `EnumName.Variant` or `EnumName.Variant(a, b)`.
        # Detected by lookahead so ordinary literal/expr patterns are unaffected.
        if (self.check(TokenType.IDENT) and self.peek(1).type == TokenType.DOT
                and self.peek(2).type == TokenType.IDENT):
            enum_name = self.current().value
            variant_name = self.peek(2).value
            after = self.peek(3).type
            if after == TokenType.LPAREN:
                self.advance(); self.advance(); self.advance()  # IDENT . IDENT
                self.advance()  # (
                binds = []
                while not self.check(TokenType.RPAREN) and not self.check(TokenType.EOF):
                    binds.append(self.expect(TokenType.IDENT, "Expected bind name").value)
                    if not self.match(TokenType.COMMA):
                        break
                self.expect(TokenType.RPAREN)
                return EnumPattern(enum_name=enum_name, variant_name=variant_name, binds=binds)
            if after in (TokenType.LBRACE, TokenType.IF):
                self.advance(); self.advance(); self.advance()  # IDENT . IDENT
                return EnumPattern(enum_name=enum_name, variant_name=variant_name, binds=[])
        return self.parse_expr()

    # ── Expressions (precedence climbing) ────────────────────────────────────
    # assign > ternary > or > and > bitor > bitxor > bitand > equality
    #   > comparison > shift > additive > multiplicative > power > unary > postfix

    def parse_expr(self) -> Expr:
        return self.parse_assign()

    def parse_assign(self) -> Expr:
        left = self.parse_ternary()
        assign_ops = {
            TokenType.ASSIGN:     '=',
            TokenType.PLUS_EQ:    '+=',
            TokenType.MINUS_EQ:   '-=',
            TokenType.STAR_EQ:    '*=',
            TokenType.SLASH_EQ:   '/=',
            TokenType.PERCENT_EQ: '%=',
        }
        if self.current().type in assign_ops:
            op = assign_ops[self.advance().type]
            value = self.parse_assign()
            if isinstance(left, Ident):
                return Assign(name=left.name, op=op, value=value)
            elif isinstance(left, (Member, Index)):
                return Assign(name=left, op=op, value=value)
            self.error("Invalid assignment target")
        return left

    def parse_ternary(self) -> Expr:
        cond = self.parse_or()
        if self.match(TokenType.QUESTION):
            then_expr = self.parse_expr()
            self.expect(TokenType.COLON, "Expected ':' in ternary expression")
            else_expr = self.parse_ternary()
            return Ternary(cond=cond, then_expr=then_expr, else_expr=else_expr)
        return cond

    def parse_or(self) -> Expr:
        left = self.parse_and()
        while self.check(TokenType.OR, TokenType.COALESCE):
            op_tok = self.advance()
            right = self.parse_and()
            op = 'or' if op_tok.type == TokenType.OR else '??'
            left = BinOp(op=op, left=left, right=right)
        return left

    def parse_and(self) -> Expr:
        left = self.parse_bitor()
        while self.check(TokenType.AND):
            self.advance()
            right = self.parse_bitor()
            left = BinOp(op='and', left=left, right=right)
        return left

    def parse_bitor(self) -> Expr:
        left = self.parse_bitxor()
        while self.check(TokenType.PIPE):
            self.advance()
            right = self.parse_bitxor()
            left = BinOp(op='|', left=left, right=right)
        return left

    def parse_bitxor(self) -> Expr:
        left = self.parse_bitand()
        while self.check(TokenType.CARET):
            self.advance()
            right = self.parse_bitand()
            left = BinOp(op='^', left=left, right=right)
        return left

    def parse_bitand(self) -> Expr:
        left = self.parse_not()
        while self.check(TokenType.AMP):
            self.advance()
            right = self.parse_not()
            left = BinOp(op='&', left=left, right=right)
        return left

    def parse_not(self) -> Expr:
        if self.check(TokenType.NOT):
            self.advance()
            return UnaryOp(op='not', operand=self.parse_not())
        return self.parse_equality()

    def parse_equality(self) -> Expr:
        left = self.parse_comparison()
        cmp_ops = {TokenType.EQ: '==', TokenType.NEQ: '!='}
        while self.current().type in cmp_ops:
            op = cmp_ops[self.advance().type]
            right = self.parse_comparison()
            left = BinOp(op=op, left=left, right=right)
        return left

    def parse_comparison(self) -> Expr:
        left = self.parse_shift()
        cmp_ops = {
            TokenType.LT: '<',  TokenType.GT:  '>',
            TokenType.LTE: '<=', TokenType.GTE: '>=',
        }
        while self.current().type in cmp_ops:
            op = cmp_ops[self.advance().type]
            right = self.parse_shift()
            left = BinOp(op=op, left=left, right=right)
        return left

    def parse_shift(self) -> Expr:
        left = self.parse_additive()
        while self.check(TokenType.SHL, TokenType.SHR):
            op = self.advance().value
            right = self.parse_additive()
            left = BinOp(op=op, left=left, right=right)
        return left

    def parse_additive(self) -> Expr:
        left = self.parse_multiplicative()
        while self.check(TokenType.PLUS, TokenType.MINUS):
            op = self.advance().value
            right = self.parse_multiplicative()
            left = BinOp(op=op, left=left, right=right)
        return left

    def parse_multiplicative(self) -> Expr:
        left = self.parse_power()
        while self.check(TokenType.STAR, TokenType.SLASH, TokenType.PERCENT):
            op = self.advance().value
            right = self.parse_power()
            left = BinOp(op=op, left=left, right=right)
        return left

    def parse_power(self) -> Expr:
        base = self.parse_unary()
        if self.check(TokenType.POWER):
            self.advance()
            exp = self.parse_power()  # right-associative
            return BinOp(op='**', left=base, right=exp)
        return base

    def parse_unary(self) -> Expr:
        if self.check(TokenType.MINUS):
            self.advance()
            return UnaryOp(op='-', operand=self.parse_unary())
        if self.check(TokenType.NOT):
            self.advance()
            return UnaryOp(op='not', operand=self.parse_unary())
        if self.check(TokenType.TILDE):
            self.advance()
            return UnaryOp(op='~', operand=self.parse_unary())
        return self.parse_postfix()

    def parse_postfix(self) -> Expr:
        expr = self.parse_primary()
        while True:
            if self.check(TokenType.LPAREN):
                self.advance()
                args = []
                while not self.check(TokenType.RPAREN) and not self.check(TokenType.EOF):
                    args.append(self.parse_expr())
                    if not self.match(TokenType.COMMA):
                        break
                self.expect(TokenType.RPAREN)
                expr = Call(callee=expr, args=args)
            elif self.check(TokenType.LBRACKET):
                self.advance()
                idx = self.parse_expr()
                self.expect(TokenType.RBRACKET)
                expr = Index(obj=expr, idx=idx)
            elif self.check(TokenType.DOT):
                self.advance()
                attr = self.expect(TokenType.IDENT).value
                expr = Member(obj=expr, attr=attr)
            elif self.check(TokenType.QDOT):
                self.advance()
                attr = self.expect(TokenType.IDENT).value
                expr = SafeMember(obj=expr, attr=attr)
            else:
                break
        return expr

    def parse_primary(self) -> Expr:
        tok = self.current()

        if tok.type == TokenType.INT_LIT:
            self.advance(); return IntLit(value=tok.value)
        if tok.type == TokenType.FLOAT_LIT:
            self.advance(); return FloatLit(value=tok.value)
        if tok.type == TokenType.STRING_LIT:
            self.advance(); return StringLit(value=tok.value)
        if tok.type == TokenType.FSTRING_LIT:
            self.advance(); return self.parse_fstring(tok.value)
        if tok.type == TokenType.BOOL_LIT:
            self.advance(); return BoolLit(value=tok.value)
        if tok.type == TokenType.NULL:
            self.advance(); return NullLit()
        if tok.type == TokenType.SELF:
            self.advance(); return SelfExpr()
        if tok.type == TokenType.SUPER:
            self.advance()
            self.expect(TokenType.LPAREN)
            args = []
            while not self.check(TokenType.RPAREN) and not self.check(TokenType.EOF):
                args.append(self.parse_expr())
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RPAREN)
            return SuperCall(args=args)

        if tok.type == TokenType.LPAREN:
            self.advance()
            expr = self.parse_expr()
            self.expect(TokenType.RPAREN)
            return expr

        if tok.type == TokenType.LBRACKET:
            return self.parse_array_lit()

        if tok.type == TokenType.LBRACE:
            return self.parse_dict_lit()

        if tok.type == TokenType.NEW:
            return self.parse_new()

        # Lambda: |a, b| expr   or   |a, b| { block }   or   || expr
        if tok.type == TokenType.PIPE:
            return self.parse_lambda(empty_params=False)
        if tok.type == TokenType.OR:
            return self.parse_lambda(empty_params=True)

        if tok.type == TokenType.IDENT:
            self.advance()
            return Ident(name=tok.value)

        type_as_ident = {
            TokenType.TYPE_INT, TokenType.TYPE_FLOAT,
            TokenType.TYPE_STR, TokenType.TYPE_BOOL,
            TokenType.TYPE_VOID, TokenType.TYPE_ANY,
        }
        if tok.type in type_as_ident:
            self.advance()
            return Ident(name=tok.value)

        self.error(f"Unexpected token: {tok.type.name} ({tok.value!r})")

    def parse_lambda(self, empty_params: bool) -> Lambda:
        self.advance()  # consume '|' or '||'
        params = []
        if not empty_params:
            while not self.check(TokenType.PIPE) and not self.check(TokenType.EOF):
                pname = self.expect(TokenType.IDENT).value
                ptype = None
                if self.match(TokenType.COLON):
                    ptype = self.parse_type_hint()
                params.append(FnParam(name=pname, type_hint=ptype))
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.PIPE, "Expected closing '|' in lambda parameters")
        if self.check(TokenType.LBRACE):
            body = self.parse_block()
            return Lambda(params=params, body=body, is_block=True)
        body = self.parse_expr()
        return Lambda(params=params, body=body, is_block=False)

    def parse_array_lit(self) -> Expr:
        self.expect(TokenType.LBRACKET)
        elements = []
        while not self.check(TokenType.RBRACKET) and not self.check(TokenType.EOF):
            elem = self.parse_expr()
            if self.check(TokenType.DOTDOT):
                self.advance()
                end = self.parse_expr()
                elements.append(RangeExpr(start=elem, end=end))
            else:
                elements.append(elem)
            if not self.match(TokenType.COMMA):
                break
        self.expect(TokenType.RBRACKET)
        return ArrayLit(elements=elements)

    def parse_dict_lit(self) -> DictLit:
        self.expect(TokenType.LBRACE)
        pairs = []
        while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
            if self.check(TokenType.IDENT):
                key = StringLit(value=self.advance().value)
            elif self.check(TokenType.STRING_LIT):
                key = StringLit(value=self.advance().value)
            else:
                self.expect(TokenType.LBRACKET, "Expected dict key")
                key = self.parse_expr()
                self.expect(TokenType.RBRACKET)
            self.expect(TokenType.COLON, "Expected ':' after dict key")
            val = self.parse_expr()
            pairs.append((key, val))
            if not self.match(TokenType.COMMA):
                break
        self.expect(TokenType.RBRACE)
        return DictLit(pairs=pairs)

    def parse_new(self) -> Expr:
        self.expect(TokenType.NEW)
        name = self.expect(TokenType.IDENT).value
        if self.check(TokenType.LBRACE):
            self.advance()
            fields = {}
            while not self.check(TokenType.RBRACE) and not self.check(TokenType.EOF):
                fname = self.expect(TokenType.IDENT).value
                self.expect(TokenType.COLON)
                fval = self.parse_expr()
                fields[fname] = fval
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RBRACE)
            return StructCreate(name=name, fields=fields)
        # Class instantiation: new ClassName(args)
        args = []
        if self.match(TokenType.LPAREN):
            while not self.check(TokenType.RPAREN) and not self.check(TokenType.EOF):
                args.append(self.parse_expr())
                if not self.match(TokenType.COMMA):
                    break
            self.expect(TokenType.RPAREN)
        return NewInstance(name=name, args=args)

    # ── f-string sub-parsing ─────────────────────────────────────────────────

    def parse_fstring(self, raw: str) -> FStringLit:
        parts = []
        buf = []
        i = 0
        n = len(raw)
        while i < n:
            ch = raw[i]
            if ch == '{':
                if buf:
                    parts.append(('str', ''.join(buf)))
                    buf = []
                depth = 1
                j = i + 1
                start = j
                while j < n and depth > 0:
                    if raw[j] == '{':
                        depth += 1
                    elif raw[j] == '}':
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                expr_src = raw[start:j]
                sub_tokens = Lexer(expr_src).tokenize()
                sub_parser = Parser(sub_tokens)
                expr_ast = sub_parser.parse_expr()
                parts.append(('expr', expr_ast))
                i = j + 1
            else:
                buf.append(ch)
                i += 1
        if buf:
            parts.append(('str', ''.join(buf)))
        return FStringLit(parts=parts)
