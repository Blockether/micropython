"""Statement grammar for ast.parse. Expressions share one token cursor."""

import ast as a
from ast_expressions import Parser, _identifier, set_context
from ast_tokens import tokenize

_AUG = {
    "+=": a.Add, "-=": a.Sub, "*=": a.Mult, "@=": a.MatMult, "/=": a.Div,
    "%=": a.Mod, "**=": a.Pow, "<<=": a.LShift, ">>=": a.RShift, "|=": a.BitOr,
    "^=": a.BitXor, "&=": a.BitAnd, "//=": a.FloorDiv,
}
_END = (";", "\n", "")


class _Statements(Parser):
    def block(self):
        body = []
        while self.peek() not in ("", "<dedent>"):
            body.extend(self.statement())
        return body

    def suite(self):
        self.expect(":")
        if not self.take("\n"):
            return self.simple_line()
        self.expect("<indent>")
        body = self.block()
        self.expect("<dedent>")
        return body

    def compound(self, node, start):
        # Exclude logical newlines and closing dedents from source spans.
        end = self.pos - 1
        while self.tokens[end][0] in ("<dedent>", "\n"):
            end -= 1
        node.lineno, node.col_offset = self.tokens[start][1:3]
        node.end_lineno, node.end_col_offset = self.tokens[end][3:5]
        return node

    def statement(self):
        decorators = []
        while self.take("@"):
            decorators.append(self.named())
            self.expect("\n")
        start = self.pos
        is_async = self.take("async")
        if self.take("def"):
            name = self.name()
            params = self.type_params()
            self.expect("(")
            args = self.parameters()
            returns = self.expression() if self.take("->") else None
            kind = a.AsyncFunctionDef if is_async else a.FunctionDef
            node = kind(name, args, self.suite(), decorators, returns, None, params)
        elif not is_async and self.take("class"):
            name = self.name()
            params = self.type_params()
            bases, keywords = self.call_args() if self.take("(") else ([], [])
            node = a.ClassDef(name, bases, keywords, self.suite(), decorators, params)
        elif decorators:
            raise SyntaxError("expected a function or class")
        elif self.take("for"):
            target = self.targets()
            self.expect("in")
            it = self._sequence(False)
            kind = a.AsyncFor if is_async else a.For
            node = kind(target, it, self.suite(), self.otherwise(), None)
        elif self.take("with"):
            kind = a.AsyncWith if is_async else a.With
            node = kind(self.with_items(), self.suite(), None)
        elif is_async:
            raise SyntaxError("expected def, with or for")
        elif self.take("if"):
            return [self.branch(start)]
        elif self.take("while"):
            node = a.While(self.named(), self.suite(), self.otherwise())
        elif self.take("try"):
            node = self.try_block()
        elif self.peek() == "match" and self.match_header():
            self.pos += 1
            node = self.match_block()
        else:
            return self.simple_line()
        return [self.compound(node, start)]

    def type_params(self):
        result = []
        if self.take("["):
            while True:
                start = self.pos
                if self.take("**"):
                    param = a.ParamSpec(self.name())
                elif self.take("*"):
                    param = a.TypeVarTuple(self.name())
                else:
                    name = self.name()
                    param = a.TypeVar(name, self.expression() if self.take(":") else None)
                result.append(self.mark(param, start))
                if not self.take(",") or self.peek() == "]":
                    break
            self.expect("]")
        return result

    def otherwise(self):
        return self.suite() if self.take("else") else []

    def branch(self, start):
        test = self.named()
        body = self.suite()
        rest = [self.branch(self.pos - 1)] if self.take("elif") else self.otherwise()
        return self.compound(a.If(test, body, rest), start)

    def with_items(self):
        # Prefer grouped items, then retry as a single expression (e.g. a
        # generator, empty tuple or parenthesized assignment expression).
        if self.peek() == "(" and self.after_group() == ":":
            start = self.pos
            self.pos += 1
            try:
                return self.item_list(True)
            except SyntaxError:
                self.pos = start
        return self.item_list(False)

    def item_list(self, grouped):
        items = []
        while True:
            context = self.expression()
            target = None
            if self.take("as"):
                if self.take("*"):
                    start = self.pos - 1
                    target = self.mark(a.Starred(self.primary(), a.Store()), start)
                else:
                    target = self.primary()
                set_context(target, a.Store())
            items.append(a.withitem(context, target))
            if not self.take(",") or (grouped and self.peek() == ")"):
                break
        if grouped:
            self.expect(")")
        return items

    def after_group(self):
        depth = 0
        for i in range(self.pos, len(self.tokens)):
            text = self.tokens[i][0]
            if text == "(":
                depth += 1
            elif text == ")":
                depth -= 1
                if not depth:
                    return self.tokens[i + 1][0]

    def try_block(self):
        body = self.suite()
        handlers = []
        star = False
        while self.take("except"):
            start = self.pos - 1
            starred = self.take("*")
            if handlers and star != starred:
                raise SyntaxError("mixed except and except*")
            star = starred
            exc = self.expression() if star or self.peek() != ":" else None
            name = self.name() if exc and self.take("as") else None
            handlers.append(self.compound(a.ExceptHandler(exc, name, self.suite()), start))
        rest = self.otherwise() if handlers else []
        final = self.suite() if self.take("finally") else []
        if not handlers and not final:
            raise SyntaxError("expected except or finally")
        kind = a.TryStar if star else a.Try
        return kind(body, handlers, rest, final)

    def simple_line(self):
        result = [self.simple()]
        while self.take(";") and self.peek() != "\n":
            result.append(self.simple())
        self.expect("\n")
        return result

    def simple(self):
        start = self.pos
        if self.take("pass"):
            node = a.Pass()
        elif self.take("break"):
            node = a.Break()
        elif self.take("continue"):
            node = a.Continue()
        elif self.take("return"):
            node = a.Return(None if self.peek() in _END else self._sequence(False))
        elif self.take("raise"):
            exc = None if self.peek() in _END else self.expression()
            node = a.Raise(exc, self.expression() if exc and self.take("from") else None)
        elif self.take("assert"):
            test = self.expression()
            node = a.Assert(test, self.expression() if self.take(",") else None)
        elif self.take("del"):
            targets = []
            while True:
                target = self.primary()
                set_context(target, a.Del())
                targets.append(target)
                if not self.take(",") or self.peek() in _END:
                    break
            node = a.Delete(targets)
        elif self.peek() in ("global", "nonlocal"):
            kind = a.Global if self.peek() == "global" else a.Nonlocal
            self.pos += 1
            names = [self.name()]
            while self.take(","):
                names.append(self.name())
            node = kind(names)
        elif self.take("import"):
            node = a.Import(self.aliases(True, False))
        elif self.take("from"):
            level = 0
            while self.peek() in (".", "..."):
                level += len(self.peek())
                self.pos += 1
            module = None if level and self.peek() == "import" else self.dotted()
            self.expect("import")
            if self.take("*"):
                aliases = [self.mark(a.alias("*", None), self.pos - 1)]
            else:
                aliases = self.aliases(False, self.take("("))
            node = a.ImportFrom(module, aliases, level)
        elif self.peek() == "type" and _identifier(self.peek(1)) and self.peek(2) in ("[", "="):
            self.pos += 1
            name = self.mark(a.Name(self.name(), a.Store()), start + 1)
            params = self.type_params()
            self.expect("=")
            node = a.TypeAlias(name, params, self.expression())
        else:
            node = self.assignment(start)
        return self.mark(node, start)

    def dotted(self):
        parts = [self.name()]
        while self.take("."):
            parts.append(self.name())
        return ".".join(parts)

    def aliases(self, dotted, grouped):
        result = []
        while True:
            start = self.pos
            name = self.dotted() if dotted else self.name()
            alias = self.name() if self.take("as") else None
            result.append(self.mark(a.alias(name, alias), start))
            if not self.take(",") or (grouped and self.peek() == ")"):
                break
        if grouped:
            self.expect(")")
        return result

    def assignment(self, start):
        left = self.expressions()
        op = self.peek()
        if op == ":" or op in _AUG:
            if not isinstance(left, (a.Name, a.Attribute, a.Subscript)):
                raise SyntaxError("invalid assignment target")
            set_context(left, a.Store())
            self.pos += 1
            if op == ":":
                simple = int(isinstance(left, a.Name) and self.tokens[start][0] != "(")
                annotation = self.expression()
                value = self.expressions() if self.take("=") else None
                return a.AnnAssign(left, annotation, value, simple)
            return a.AugAssign(left, _AUG[op](), self.expressions())
        targets = []
        while self.take("="):
            set_context(left, a.Store())
            targets.append(left)
            left = self.expressions()
        return a.Assign(targets, left, None) if targets else a.Expr(left)

    def match_header(self):
        # `match` remains a valid identifier outside a match suite.
        i = self.pos + 1
        while self.tokens[i][0] not in ("", "\n"):
            i += 1
        return i > self.pos + 2 and self.tokens[i - 1][0] == ":"

    def subject(self):
        start = self.pos
        items = []
        while True:
            pos = self.pos
            if self.take("*"):
                item = self.mark(a.Starred(self.binary(), a.Load()), pos)
            else:
                item = self.named()
            items.append(item)
            if not self.take(","):
                if len(items) == 1:
                    if isinstance(item, a.Starred):
                        raise SyntaxError("expected comma")
                    return item
                break
            if self.peek() == ":":
                break
        return self.mark(a.Tuple(items, a.Load()), start)

    def match_block(self):
        subject = self.subject()
        self.expect(":")
        self.expect("\n")
        self.expect("<indent>")
        cases = []
        while self.take("case"):
            pattern = self.sequence(None)
            guard = self.named() if self.take("if") else None
            cases.append(a.match_case(pattern, guard, self.suite()))
        self.expect("<dedent>")
        if not cases:
            raise SyntaxError("expected case")
        return a.Match(subject, cases)

    def sequence(self, opening):
        start = self.pos
        close = None
        if opening:
            self.pos += 1
            close = ")" if opening == "(" else "]"
        patterns = []
        comma = False
        while self.peek() not in (close, ":", "if"):
            if self.take("*"):
                pos = self.pos - 1
                name = self.name()
                patterns.append(self.mark(a.MatchStar(None if name == "_" else name), pos))
            else:
                patterns.append(self.pattern())
            if not self.take(","):
                break
            comma = True
        if close:
            self.expect(close)
        elif not patterns:
            raise SyntaxError("expected pattern")
        if opening != "[" and len(patterns) == 1 and not comma:
            if isinstance(patterns[0], a.MatchStar):
                raise SyntaxError("expected sequence pattern")
            return patterns[0]
        return self.mark(a.MatchSequence(patterns), start)

    def pattern(self):
        start = self.pos
        options = [self.closed_pattern()]
        while self.take("|"):
            options.append(self.closed_pattern())
        pattern = options[0] if len(options) == 1 else self.mark(a.MatchOr(options), start)
        if self.take("as"):
            pattern = self.mark(a.MatchAs(pattern, self.capture()), start)
        return pattern

    def capture(self):
        name = self.name()
        if name == "_":
            raise SyntaxError("cannot use '_' as target")
        return name

    def closed_pattern(self):
        start = self.pos
        text = self.peek()
        if text in ("(", "["):
            return self.sequence(text)
        if self.take("{"):
            keys, patterns, rest = [], [], None
            while self.peek() != "}":
                if self.take("**"):
                    rest = self.capture()
                    self.take(",")
                    break
                keys.append(self.pattern_value())
                self.expect(":")
                patterns.append(self.pattern())
                if not self.take(","):
                    break
            self.expect("}")
            node = a.MatchMapping(keys, patterns, rest)
        elif text in ("None", "True", "False"):
            node = a.MatchSingleton(self.atom().value)
        elif self.peek(1) in (".", "("):
            if text == "_":
                raise SyntaxError("expected pattern")
            cls = self.pattern_name()
            if self.take("("):
                args, attrs, values = [], [], []
                while self.peek() != ")":
                    if self.peek(1) == "=":
                        attrs.append(self.name())
                        self.expect("=")
                        values.append(self.pattern())
                    elif attrs:
                        raise SyntaxError("positional pattern follows keyword pattern")
                    else:
                        args.append(self.pattern())
                    if not self.take(","):
                        break
                self.expect(")")
                node = a.MatchClass(cls, args, attrs, values)
            else:
                node = a.MatchValue(cls)
        elif _identifier(text) and "'" not in text and '"' not in text:
            name = self.name()
            node = a.MatchAs(None, None if name == "_" else name)
        else:
            node = a.MatchValue(self.pattern_value())
        return self.mark(node, start)

    def pattern_name(self):
        start = self.pos
        value = self.mark(a.Name(self.name(), a.Load()), start)
        while self.take("."):
            value = self.mark(a.Attribute(value, self.name(), a.Load()), start)
        return value

    def pattern_value(self):
        # Mapping keys allow dotted names, but not arbitrary primary expressions.
        if self.peek(1) == ".":
            return self.pattern_name()
        start = self.pos
        negative = self.take("-")
        if self.peek() in ("(", "[", "{"):
            raise SyntaxError("expected literal pattern")
        value = self.atom()
        if isinstance(value, a.JoinedStr) and not negative:
            return value
        if not isinstance(value, a.Constant) or value.value is Ellipsis:
            raise SyntaxError("expected literal pattern")
        kind = type(value.value)
        if negative:
            if kind not in (int, float, complex):
                raise SyntaxError("expected number")
            value = self.mark(a.UnaryOp(a.USub(), value), start)
        if self.peek() in ("+", "-"):
            if kind not in (int, float):
                raise SyntaxError("expected real number")
            op = a.Add() if self.peek() == "+" else a.Sub()
            self.pos += 1
            if self.peek() == "(":
                raise SyntaxError("expected imaginary number")
            imag = self.atom()
            if not isinstance(imag, a.Constant) or not isinstance(imag.value, complex):
                raise SyntaxError("expected imaginary number")
            value = self.mark(a.BinOp(value, op, imag), start)
        return value


def parse(source, mode="exec"):
    parser = _Statements(tokenize(source))
    if mode == "func_type":
        parser.expect("(")
        args = []
        if parser.peek() != ")":
            while True:
                if parser.take("**"):
                    args.append(parser.expression())
                    break
                if parser.take("*"):
                    args.append(parser.expression())
                    if parser.take(","):
                        parser.expect("**")
                        args.append(parser.expression())
                    break
                args.append(parser.expression())
                if not parser.take(","):
                    break
        parser.expect(")")
        parser.expect("->")
        result = a.FunctionType(args, parser.expression())
        parser.expect("\n")
    elif mode == "single":
        result = a.Interactive(parser.statement())
    elif mode == "exec":
        result = a.Module(parser.block(), [])
    else:
        raise ValueError("invalid mode")
    if parser.peek():
        raise SyntaxError("unexpected token")
    return result
