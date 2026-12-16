"""Static type annotation expressions only. Never run annotation code."""


class AST:
    pass


class expr(AST):
    pass


class Expression(AST):
    def __init__(self, body):
        self.body = body


class Constant(expr):
    def __init__(self, value):
        self.value = value


class Name(expr):
    def __init__(self, id):
        self.id = id


class Attribute(expr):
    def __init__(self, value, attr):
        self.value = value
        self.attr = attr


class Subscript(expr):
    def __init__(self, value, slice):
        self.value = value
        self.slice = slice


class Tuple(expr):
    def __init__(self, elts):
        self.elts = elts


class List(expr):
    def __init__(self, elts):
        self.elts = elts


class Starred(expr):
    def __init__(self, value):
        self.value = value


class BitOr(AST):
    pass


class BinOp(expr):
    def __init__(self, left, op, right):
        self.left = left
        self.op = op
        self.right = right


_CONSTANTS = {"True": True, "False": False, "None": None}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}
_HEX = {"x": 2, "u": 4, "U": 8}


class _Parser:
    def __init__(self, source):
        self.source = source
        self.pos = 0
        self.space()

    def peek(self):
        return self.source[self.pos : self.pos + 1]

    def space(self):
        while self.peek().isspace():
            self.pos += 1

    def take(self, token):
        if self.source[self.pos : self.pos + len(token)] != token:
            return False
        self.pos += len(token)
        self.space()
        return True

    def name(self):
        start = self.pos
        c = self.peek()
        if not (c.isalpha() or c == "_"):
            raise SyntaxError("expected name")
        while c.isalpha() or c == "_" or "0" <= c <= "9":
            self.pos += 1
            c = self.peek()
        name = self.source[start : self.pos]
        self.space()
        return name

    def string(self, quote):
        self.pos += 1
        chars = []
        while True:
            c = self.peek()
            self.pos += 1
            if c == quote:
                self.space()
                return Constant("".join(chars))
            if not c or c in "\r\n":
                raise SyntaxError("unterminated string")
            if c == "\\":
                c = self.peek()
                self.pos += 1
                if c in _HEX:
                    end = self.pos + _HEX[c]
                    digits = self.source[self.pos : end]
                    if len(digits) != _HEX[c] or any(
                        d not in "0123456789abcdefABCDEF" for d in digits
                    ):
                        raise SyntaxError("invalid escape")
                    c = chr(int(digits, 16))
                    self.pos = end
                elif c not in "\\'\"":
                    c = _ESCAPES.get(c, "\\" + c)
            chars.append(c)

    def sequence(self, close, as_list=False):
        items = []
        comma = False
        while self.peek() != close:
            starred = self.take("*")
            item = self.union()
            items.append(Starred(item) if starred else item)
            if not self.take(","):
                break
            comma = True
        if not self.take(close):
            raise SyntaxError("expected " + close)
        if as_list:
            return List(items)
        if not items and close == "]":
            raise SyntaxError("empty subscript")
        if not comma and items and isinstance(items[0], Starred):
            if close == ")":
                raise SyntaxError("starred expression requires a sequence")
            comma = True
        return Tuple(items) if comma or not items else items[0]

    def atom(self):
        c = self.peek()
        if c == "'" or c == '"':
            return self.string(c)
        if "0" <= c <= "9":
            start = self.pos
            while "0" <= self.peek() <= "9":
                self.pos += 1
            number = int(self.source[start : self.pos])
            self.space()
            return Constant(number)
        if self.take("..."):
            return Constant(Ellipsis)
        if self.take("("):
            return self.sequence(")")
        if self.take("["):
            return self.sequence("]", True)
        name = self.name()
        if name in _CONSTANTS:
            return Constant(_CONSTANTS[name])
        return Name(name)

    def primary(self):
        node = self.atom()
        while True:
            if self.take("."):
                node = Attribute(node, self.name())
            elif self.take("["):
                node = Subscript(node, self.sequence("]"))
            else:
                return node

    def union(self):
        node = self.primary()
        while self.take("|"):
            node = BinOp(node, BitOr(), self.primary())
        return node


def parse(source, filename="<unknown>", mode="exec"):
    if mode != "eval":
        raise ValueError("only annotation expressions are supported")
    parser = _Parser(source)
    body = parser.union()
    if parser.peek():
        raise SyntaxError("unexpected token in annotation")
    return Expression(body)


def _primary(node):
    text = unparse(node)
    return "(" + text + ")" if isinstance(node, BinOp) else text


def unparse(node):
    if isinstance(node, Expression):
        return unparse(node.body)
    if isinstance(node, Starred):
        return "*" + unparse(node.value)
    if isinstance(node, Name):
        return node.id
    if isinstance(node, Constant):
        return "..." if node.value is Ellipsis else repr(node.value)
    if isinstance(node, Attribute):
        return _primary(node.value) + "." + node.attr
    if isinstance(node, Subscript):
        text = unparse(node.slice)
        if isinstance(node.slice, Tuple) and node.slice.elts:
            text = text[1:-1]
        return _primary(node.value) + "[" + text + "]"
    if isinstance(node, (List, Tuple)):
        text = ", ".join(unparse(item) for item in node.elts)
        if isinstance(node, List):
            return "[" + text + "]"
        return "(" + text + (",)" if len(node.elts) == 1 else ")")
    if isinstance(node, BinOp) and isinstance(node.op, BitOr):
        return unparse(node.left) + " | " + _primary(node.right)
    raise TypeError("unsupported annotation node")
