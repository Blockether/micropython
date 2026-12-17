"""Expression grammar shared by ast.parse modes. Never execute the input."""

import ast as a
from ast_tokens import _string, tokenize


_KEYWORDS = (
    "False None True and as assert async await break class continue def del elif else except "
    "finally for from global if import in is lambda nonlocal not or pass raise return try while "
    "with yield"
).split()
_CONSTANTS = {"True": True, "False": False, "None": None, "...": Ellipsis}
_END = ("", "\n", ";", ":", "=", ")", "]", "}")
_UNARY = {"+": a.UAdd, "-": a.USub, "~": a.Invert}
_COMPARE = {
    "<": a.Lt, "<=": a.LtE, ">": a.Gt, ">=": a.GtE, "==": a.Eq, "!=": a.NotEq,
    "in": a.In, "not": a.NotIn, "is": a.Is,
}
# Precedence 3 is 'not', 4 comparisons, 11 unary arithmetic.
_BINARY = {
    "|": (5, a.BitOr), "^": (6, a.BitXor), "&": (7, a.BitAnd),
    "<<": (8, a.LShift), ">>": (8, a.RShift),
    "+": (9, a.Add), "-": (9, a.Sub),
    "*": (10, a.Mult), "@": (10, a.MatMult), "/": (10, a.Div),
    "//": (10, a.FloorDiv), "%": (10, a.Mod), "**": (12, a.Pow),
}


def set_context(node, ctx):
    if isinstance(node, (a.List, a.Tuple)):
        for item in node.elts:
            set_context(item, ctx)
    elif isinstance(node, a.Starred) and isinstance(ctx, a.Store):
        set_context(node.value, ctx)
    elif not isinstance(node, (a.Name, a.Subscript, a.Attribute)):
        raise SyntaxError("invalid assignment target")
    node.ctx = ctx
    return node


def _identifier(text):
    if not text or text in _KEYWORDS:
        return False
    return text[0].isalpha() or text[0] == "_" or ord(text[0]) >= 128


class Parser:
    @classmethod
    def from_source(cls, source):
        names = {}
        return cls(tokenize(source, names), names)

    def __init__(self, tokens, names=None):
        self.tokens = tokens
        self.names = names
        self.pos = 0

    def peek(self, offset=0):
        index = self.pos + offset
        return self.tokens[index][0] if index < len(self.tokens) else ""

    def take(self, text):
        if self.peek() != text:
            return False
        self.pos += 1
        return True

    def expect(self, text):
        if not self.take(text):
            raise SyntaxError("expected " + text)

    def name(self):
        text = self.peek()
        if not _identifier(text) or _quote(text) >= 0:
            raise SyntaxError("expected name")
        self.pos += 1
        return self.names.get(text, text) if self.names else text

    def mark(self, node, start):
        first = self.tokens[start]
        last = self.tokens[self.pos - 1]
        node.lineno, node.col_offset = first[1], first[2]
        node.end_lineno, node.end_col_offset = last[3], last[4]
        return node

    def expression(self):
        start = self.pos
        if self.take("lambda"):
            args = self.parameters(":")
            return self.mark(a.Lambda(args, self.expression()), start)
        body = self.binary(1)
        if self.take("if"):
            test = self.binary(1)
            self.expect("else")
            return self.mark(a.IfExp(test, body, self.expression()), start)
        return body

    def named(self):
        if self.peek(1) != ":=":
            return self.expression()
        start = self.pos
        target = self.mark(a.Name(self.name(), a.Store()), start)
        self.expect(":=")
        return self.mark(a.NamedExpr(target, self.expression()), start)

    def yield_expr(self):
        start = self.pos
        self.expect("yield")
        if self.take("from"):
            return self.mark(a.YieldFrom(self.expression()), start)
        value = None if self.peek() in _END else self._sequence(False)
        return self.mark(a.Yield(value), start)

    def expressions(self):
        return self.yield_expr() if self.peek() == "yield" else self._sequence(False)

    def targets(self):
        return set_context(self._sequence(True), a.Store())

    def _sequence(self, target, starred=True):
        start = self.pos
        items = []
        while True:
            pos = self.pos
            if starred and self.take("*"):
                item = self.mark(a.Starred(self.binary(), a.Load()), pos)
            else:
                item = self.primary() if target else self.expression()
            items.append(item)
            if not self.take(","):
                if len(items) == 1:
                    return item
                break
            if self.peek() in _END or (target and self.peek() == "in"):
                break
        return self.mark(a.Tuple(items, a.Load()), start)

    def binary(self, minimum=5):
        start = self.pos
        text = self.peek()
        if minimum <= 3 and self.take("not"):
            node = self.mark(a.UnaryOp(a.Not(), self.binary(3)), start)
        elif text in _UNARY:
            self.pos += 1
            node = self.mark(a.UnaryOp(_UNARY[text](), self.binary(11)), start)
        elif self.take("await"):
            node = self.mark(a.Await(self.primary()), start)
        else:
            node = self.primary()
        while True:
            text = self.peek()
            if minimum <= 4 and text in _COMPARE:
                ops, values = [], []
                while self.peek() in _COMPARE:
                    text = self.peek()
                    self.pos += 1
                    if text == "not":
                        self.expect("in")
                    op = a.IsNot if text == "is" and self.take("not") else _COMPARE[text]
                    ops.append(op())
                    values.append(self.binary())
                node = self.mark(a.Compare(node, ops, values), start)
            elif (minimum <= 2 and text == "and") or (minimum == 1 and text == "or"):
                values = [node]
                while self.take(text):
                    values.append(self.binary(3 if text == "and" else 2))
                node = self.mark(a.BoolOp(a.And() if text == "and" else a.Or(), values), start)
            else:
                entry = _BINARY.get(text)
                if not entry or entry[0] < minimum:
                    return node
                self.pos += 1
                right = self.binary(11 if text == "**" else entry[0] + 1)
                node = self.mark(a.BinOp(node, entry[1](), right), start)

    def primary(self):
        start = self.pos
        node = self.atom()
        while True:
            if self.take("."):
                node = self.mark(a.Attribute(node, self.name(), a.Load()), start)
            elif self.take("["):
                node = self.mark(a.Subscript(node, self._slices(), a.Load()), start)
            elif self.take("("):
                args, keywords = self.call_args(generator=True)
                node = self.mark(a.Call(node, args, keywords), start)
            else:
                return node

    def _slices(self):
        start = self.pos
        items = []
        comma = False
        while True:
            pos = self.pos
            if self.take("*"):
                value = self.mark(a.Starred(self.expression(), a.Load()), pos)
            else:
                walrus = self.peek(1) == ":="
                value = None if self.peek() == ":" else self.named()
                if not walrus and self.take(":"):
                    upper = None if self.peek() in (":", ",", "]") else self.expression()
                    step = None
                    if self.take(":") and self.peek() not in (",", "]"):
                        step = self.expression()
                    value = self.mark(a.Slice(value, upper, step), pos)
            items.append(value)
            if not self.take(","):
                break
            comma = True
            if self.peek() == "]":
                break
        if comma or isinstance(value, a.Starred):
            value = self.mark(a.Tuple(items, a.Load()), start)
        self.expect("]")
        return value

    def atom(self):
        start = self.pos
        text = self.peek()
        if text in _CONSTANTS:
            self.pos += 1
            node = a.Constant(_CONSTANTS[text], None)
        elif text in ("(", "[", "{"):
            self.pos += 1
            return self._display(text, start)
        elif text and (text[0].isdigit() or (text[0] == "." and len(text) > 1)):
            self.pos += 1
            node = a.Constant(_number(text), None)
        elif _quote(text) >= 0:
            node = self._strings()
        else:
            node = a.Name(self.name(), a.Load())
        return self.mark(node, start)

    def _display(self, opening, start):
        close = {"(": ")", "[": "]", "{": "}"}[opening]
        if opening == "(" and self.peek() == "yield":
            node = self.yield_expr()
            self.expect(close)
            return node
        keys, items = [], []
        mapping = opening == "{" and self.peek() in ("}", "**")
        while self.peek() != close:
            pos = self.pos
            if mapping and self.take("**"):
                keys.append(None)
                value = self.binary()
            elif not mapping and self.take("*"):
                value = self.mark(a.Starred(self.binary(), a.Load()), pos)
            else:
                walrus = self.peek(1) == ":="
                value = self.named()
                if opening == "{" and not items and self.peek() == ":":
                    mapping = True
                if mapping:
                    if walrus:
                        raise SyntaxError("invalid dictionary key")
                    self.expect(":")
                    keys.append(value)
                    value = self.expression()
                if not items and self.peek() in ("for", "async"):
                    generators = self._generators()
                    self.expect(close)
                    if mapping:
                        node = a.DictComp(keys[0], value, generators)
                    else:
                        cls = {"(": a.GeneratorExp, "[": a.ListComp, "{": a.SetComp}[opening]
                        node = cls(value, generators)
                    return self.mark(node, start)
            items.append(value)
            if not self.take(","):
                self.expect(close)
                if opening == "(" and len(items) == 1:
                    if isinstance(value, a.Starred):
                        raise SyntaxError("expected comma")
                    return value
                break
        else:
            self.expect(close)
        if opening == "{":
            node = a.Dict(keys, items) if mapping else a.Set(items)
        else:
            node = (a.List if opening == "[" else a.Tuple)(items, a.Load())
        return self.mark(node, start)

    def _generators(self):
        generators = []
        while self.peek() in ("for", "async"):
            is_async = int(self.take("async"))
            self.expect("for")
            target = self.targets()
            self.expect("in")
            iterable = self.binary(1)
            tests = []
            while self.take("if"):
                tests.append(self.binary(1))
            generators.append(a.comprehension(target, iterable, tests, is_async))
        return generators

    def call_args(self, close=")", generator=False):
        args, keywords = [], []
        unpack = False
        while self.peek() != close:
            pos = self.pos
            if self.take("**"):
                unpack = True
                keywords.append(self.mark(a.keyword(None, self.expression()), pos))
            elif self.take("*"):
                if unpack:
                    raise SyntaxError("iterable unpacking after keyword unpacking")
                args.append(self.mark(a.Starred(self.expression(), a.Load()), pos))
            elif self.peek(1) == "=":
                name = self.name()
                self.expect("=")
                keywords.append(self.mark(a.keyword(name, self.expression()), pos))
            else:
                if keywords:
                    raise SyntaxError("positional argument after keyword argument")
                item = self.named()
                if self.peek() in ("for", "async"):
                    if args or not generator:
                        raise SyntaxError("generator expression must be parenthesized")
                    generators = self._generators()
                    self.expect(close)
                    return [self.mark(a.GeneratorExp(item, generators), pos - 1)], []
                args.append(item)
            if not self.take(","):
                break
        self.expect(close)
        return args, keywords

    def _parameter(self, annotated, vararg=False):
        start = self.pos
        name = self.name()
        annotation = None
        if annotated and self.take(":"):
            pos = self.pos
            if vararg and self.take("*"):
                annotation = self.mark(a.Starred(self.binary(), a.Load()), pos)
            else:
                annotation = self.expression()
        return self.mark(a.arg(name, annotation, None), start)

    def parameters(self, close=")"):
        positional, args, defaults, kwonly, kw_defaults = [], [], [], [], []
        vararg = kwarg = None
        keyword_only = False
        annotated = close != ":"
        while self.peek() != close:
            if kwarg is not None:
                raise SyntaxError("arguments after **kwargs")
            if self.take("/"):
                if positional or keyword_only or not args:
                    raise SyntaxError("invalid positional separator")
                positional, args = args, []
            elif self.take("**"):
                kwarg = self._parameter(annotated)
            elif self.take("*"):
                if keyword_only:
                    raise SyntaxError("duplicate *")
                keyword_only = True
                if self.peek() != ",":
                    vararg = self._parameter(annotated, vararg=True)
            else:
                arg = self._parameter(annotated)
                default = self.expression() if self.take("=") else None
                if keyword_only:
                    kwonly.append(arg)
                    kw_defaults.append(default)
                else:
                    args.append(arg)
                    if default is not None:
                        defaults.append(default)
                    elif defaults:
                        raise SyntaxError("non-default argument follows default argument")
            if not self.take(","):
                break
        if keyword_only and not vararg and not kwonly:
            raise SyntaxError("named arguments must follow bare *")
        self.expect(close)
        return a.arguments(positional, args, vararg, kwonly, kw_defaults, kwarg, defaults)

    def _strings(self):
        parts = []
        formatted = False
        kind = None
        binary = None
        while True:
            text = self.peek()
            q = _quote(text)
            if q < 0:
                break
            prefix = text[:q].lower()
            if binary is None:
                binary = "b" in prefix
            elif binary != ("b" in prefix):
                raise SyntaxError("cannot mix bytes and nonbytes literals")
            width = 3 if text[q : q + 3] == text[q] * 3 else 1
            body = text[q + width:-width]
            if "f" in prefix:
                formatted = True
                formatter = _FString(body, "r" in prefix, self.tokens[self.pos], q + width, width == 3)
                parts.extend(formatter.parts(0))
            else:
                value = _decode(body, "r" in prefix, binary)
                self.pos += 1
                part_kind = "u" if text[:q] == "u" else None
                if not parts and not formatted:
                    kind = part_kind
                    if _quote(self.peek()) < 0:
                        return a.Constant(value, kind)
                parts.append(self.mark(a.Constant(value, part_kind), self.pos - 1))
                continue
            self.pos += 1
        if not formatted:
            values = [part.value for part in parts]
            return a.Constant((b"" if binary else "").join(values), kind)
        return a.JoinedStr(_joined(parts))


def _number(text):
    radix = text[:2].lower() in ("0x", "0o", "0b")
    if "_" in text:
        for i, c in enumerate(text):
            if c != "_":
                continue
            if i == len(text) - 1 or text[i - 1] == "_":
                raise SyntaxError("invalid numeric literal")
            if not radix and not (text[i - 1].isdigit() and text[i + 1].isdigit()):
                raise SyntaxError("invalid numeric literal")
        text = text.replace("_", "")
    try:
        if not radix:
            if text[-1] in "jJ":
                return complex(0, float(text[:-1]))
            if "." in text or "e" in text or "E" in text:
                return float(text)
            if text[0] == "0" and text.strip("0"):
                raise SyntaxError("leading zeros in decimal literal")
        return int(text, 0)
    except ValueError:
        raise SyntaxError("invalid numeric literal")


def _quote(text):
    if not text or text[0] not in "\"'rRbBuUfF":
        return -1
    for i in range(min(3, len(text))):
        if text[i] in "'\"":
            return i
    return -1


_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
_HEX = {"x": 2, "u": 4, "U": 8}


def _decode(text, raw, binary):
    if binary and any(ord(c) > 127 for c in text):
        raise SyntaxError("non-ASCII bytes literal")
    if raw or "\\" not in text:
        return text.encode() if binary else text
    chars = list(text)
    result = []
    i = 0
    while i < len(chars):
        c = chars[i]
        i += 1
        if c == "\\" and i < len(chars):
            c = chars[i]
            i += 1
            if c == "\n":
                continue
            if "0" <= c <= "7":
                start = i - 1
                while i < min(len(chars), start + 3) and "0" <= chars[i] <= "7":
                    i += 1
                c = chr(int("".join(chars[start:i]), 8))
            elif c == "x" or (not binary and c in _HEX):
                width = _HEX[c]
                digits = chars[i : i + width]
                if len(digits) != width or any(d not in "0123456789abcdefABCDEF" for d in digits):
                    raise SyntaxError("invalid escape")
                code = int("".join(digits), 16)
                if code > 0x10ffff:
                    raise SyntaxError("invalid Unicode code point")
                c = chr(code)
                i += width
            elif c not in "\\'\"":
                if c not in _ESCAPES:
                    result.append("\\")
                c = _ESCAPES.get(c, c)
        result.append(c)
    if binary:
        return bytes([ord(c) & 255 for c in result])
    return "".join(result)


def _joined(parts):
    # Fold adjacent constants before dropping empty runs: even an empty
    # literal contributes its source span and the first literal sets kind.
    nodes = []
    i = 0
    while i < len(parts):
        node = parts[i]
        i += 1
        if isinstance(node, a.Constant):
            start = i - 1
            while i < len(parts) and isinstance(parts[i], a.Constant):
                i += 1
            if i > start + 1:
                node.value = "".join(parts[j].value for j in range(start, i))
                node.end_lineno = parts[i - 1].end_lineno
                node.end_col_offset = parts[i - 1].end_col_offset
            if not node.value:
                continue
        nodes.append(node)
    return nodes


class _FString:
    def __init__(self, body, raw, token, prefix, triple=False):
        self.triple = triple
        data = body.encode()
        self.size = len(data)
        self.data = data + b"\x00\x00\x00"
        self.raw = raw
        self.line = token[1]
        self.col = token[2] + prefix
        self.offset = self.pos = 0

    def location(self, offset):
        # Fields and text are read in source order. Count UTF-8 bytes only once.
        span = self.data[self.offset:offset]
        self.offset = offset
        if b"\n" in span:
            self.line += span.count(b"\n")
            self.col = len(span) - span.rfind(b"\n") - 1
        else:
            self.col += len(span)
        return self.line, self.col

    def mark(self, node, begin, end):
        node.lineno, node.col_offset = begin
        node.end_lineno, node.end_col_offset = self.location(end)
        return node

    def parts(self, depth):
        result = []
        start = self.pos
        data = self.data
        while self.pos < self.size:
            c = data[self.pos]
            if c not in b"{}":
                self.pos += 1
                continue
            stop = self.pos
            if depth and not self.triple and c == 125 and data[stop - 1] == 10:
                stop -= 1
            literal = _decode(data[start:stop].decode(), self.raw, False)
            if not depth and data[self.pos + 1] == c:
                self.pos += 2
                node = a.Constant(literal + chr(c), None)
                result.append(self.mark(node, self.location(start), self.pos))
            else:
                if literal:
                    node = a.Constant(literal, None)
                    result.append(self.mark(node, self.location(start), stop))
                if c == 125:
                    if depth:
                        return _joined(result)
                    raise SyntaxError("single '}' in f-string")
                if depth >= 3:
                    raise SyntaxError("f-string: expressions nested too deeply")
                self.field(result, depth)
            start = self.pos
        if depth:
            raise SyntaxError("missing '}' in f-string")
        if start < self.pos:
            literal = _decode(data[start:self.pos].decode(), self.raw, False)
            result.append(self.mark(a.Constant(literal, None), self.location(start), self.pos))
        return _joined(result)

    def separator(self, i):
        self.debug_bang = None
        # Skip nested dictionaries, slices, strings, comparisons and comments.
        data = self.data
        depth = 0
        while i < self.size:
            c = data[i]
            if c in b"'\"":
                prefix = data[max(0, i - 2):i].lower()
                i = _string(data, i, self.size, prefix.endswith(b"f") or prefix == b"fr")
                continue
            if c == 35:
                i = data.find(b"\n", i)
                if i < 0:
                    break
                continue
            # CPython 3.12 remembers the last field-level bang for debug text.
            if not depth and data[i:i + 2] == b"!=":
                self.debug_bang = i
            if data[i : i + 2] in (b"!=", b"==", b"<=", b">="):
                i += 2
                continue
            if not depth and c in b"}!=:":
                return i
            if c in b"([{":
                depth += 1
            elif c in b")]}":
                if not depth:
                    raise SyntaxError("unmatched closing bracket in f-string")
                depth -= 1
            i += 1
        raise SyntaxError("missing '}' in f-string")

    def skip_space(self, i):
        data = self.data
        while True:
            if data[i] in b" \t\r\n\f":
                i += 1
            elif data[i] == 35:
                i = data.find(b"\n", i)
                if i < 0:
                    raise SyntaxError("missing '}' in f-string")
            elif data[i:i + 2] == b"\\\n":
                i += 2
            else:
                return i

    def field(self, result, depth):
        data = self.data
        begin = self.location(self.pos)
        start = self.pos + 1
        end = self.separator(start)
        # The parentheses allow line breaks and indentation inside a field.
        parser = Parser.from_source(b"(" + data[start:end] + b")")
        row, col = begin
        parser.tokens = [
            (
                t,
                line + row - 1,
                x + col if line == 1 else x,
                last + row - 1,
                y + col if last == 1 else y,
            )
            for t, line, x, last, y in parser.tokens
        ]
        parser.expect("(")
        value = parser.expressions()
        parser.expect(")")
        debug = data[end] == 61
        if debug:
            end = self.skip_space(end + 1)
            text_end = self.debug_bang if self.debug_bang and data[end] == 58 else end
            literal = data[start:text_end].decode()
            if "#" in literal:
                literal = "\n".join(line.split("#", 1)[0] for line in literal.split("\n"))
            result.append(self.mark(a.Constant(literal, None), self.location(start), end))
        conversion = -1
        if data[end] == 33:
            if data[end + 1] not in b"sra":
                raise SyntaxError("invalid f-string conversion")
            conversion = data[end + 1]
            end = self.skip_space(end + 2)
        spec = None
        self.pos = end + 1
        if data[end] == 58:
            colon = self.location(end)
            parts = self.parts(depth + 1)
            stop = self.pos - int(not self.triple and data[self.pos - 1] == 10)
            spec = self.mark(a.JoinedStr(parts), colon, stop)
            self.pos += 1
        elif data[end] != 125:
            raise SyntaxError("expected '}' in f-string")
        elif debug and conversion == -1:
            conversion = ord("r")
        result.append(self.mark(a.FormattedValue(value, conversion, spec), begin, self.pos))


def parse(source):
    parser = Parser.from_source(source)
    body = parser._sequence(False, False)
    parser.take("\n")
    parser.expect("")
    return a.Expression(body)
