"""Token access and grammar actions for the generated parser in ast_parser.

Ports the helpers of CPython 3.12 Parser/action_helpers.c and string_parser.c.
Never execute the input.
"""

import ast as a
from ast_tokens import _NAME as _NAMES, _string, tokenize

_WS = ("\n", "<indent>", "<dedent>", "")
# Node classes have no __init__ of their own: setting the fields directly gives
# the same node and skips the generic keyword handling.
_new = object.__new__
_Load = a.Load()
_Name, _Constant, _Tuple, _List = a.Name, a.Constant, a.Tuple, a.List
_Subscript, _Attribute, _Starred = a.Subscript, a.Attribute, a.Starred


def _name(id, ctx):
    n = _new(_Name)
    n.id = id
    n.ctx = ctx
    return n


def _constant(value, kind):
    n = _new(_Constant)
    n.value = value
    n.kind = kind
    return n


def _joined_str(values):
    n = _new(a.JoinedStr)
    n.values = values
    return n


def _formatted_value(value, conversion, format_spec):
    n = _new(a.FormattedValue)
    n.value = value
    n.conversion = conversion
    n.format_spec = format_spec
    return n


_DUMMY = _name("", _Load)


def _copy(node, new):
    new.lineno, new.col_offset = node.lineno, node.col_offset
    new.end_lineno, new.end_col_offset = node.end_lineno, node.end_col_offset
    return new


class Actions:
    @classmethod
    def from_source(cls, source, line=1, column=0):
        names = {}
        classes = []
        assigns = set()
        tokens = tokenize(source, names, classes, cls.named, line, column, assigns)
        return cls(tokens, names, classes, assigns)

    def __init__(self, tokens, names, classes, assigns=None):
        self.tokens = tokens
        self.names = names
        classes.append("")
        self.cls = classes
        self.pos = 0
        # NEWLINE indexes of lines that can hold an assignment; None: any line.
        self.assigns = assigns
        self.memo = {}
        self.text = [token[0] for token in tokens]
        self.text.append("")
        self.leaves = {}
        self.numbers = {}

    def fail(self):
        raise SyntaxError("invalid syntax")

    def tok(self, text):
        pos = self.pos
        if self.text[pos] == text:
            self.pos = pos + 1
            return pos
        return None

    def at(self, node, start):
        tokens = self.tokens
        end = self.pos - 1
        while end > 0 and tokens[end][0] in _WS:
            end -= 1
        first = tokens[start]
        last = tokens[end]
        node.lineno, node.col_offset = first[1], first[2]
        node.end_lineno, node.end_col_offset = last[3], last[4]
        return node

    def mark(self, node, start):
        first = self.tokens[start]
        last = self.tokens[self.pos - 1]
        node.lineno, node.col_offset = first[1], first[2]
        node.end_lineno, node.end_col_offset = last[3], last[4]
        return node

    def NAME(self):
        pos = self.pos
        c = self.cls[pos]
        if c != "N" and c not in self.soft:
            return None
        self.pos = pos + 1
        node = self.leaves.get(pos)
        if node is None:
            text = self.text[pos]
            if self.names:
                text = self.names.get(text, text)
            # Inline _name and mark: names are the most common leaf.
            node = self.leaves[pos] = _new(_Name)
            node.id = text
            node.ctx = _Load
            token = self.tokens[pos]
            node.lineno, node.col_offset = token[1], token[2]
            node.end_lineno, node.end_col_offset = token[3], token[4]
        return node

    def NUMBER(self):
        pos = self.pos
        if self.cls[pos] != "0":
            return None
        node = self.numbers.get(pos)
        if node is None:
            self.pos = pos + 1
            text = self.text[pos]
            node = self.numbers[pos] = self.mark(_constant(_number(text), None), pos)
        self.pos = pos + 1
        return node

    def STRING(self):
        pos = self.pos
        if self.cls[pos] != "S":
            return None
        self.pos = pos + 1
        return pos

    def FSTRING_START(self):
        pos = self.pos
        if self.cls[pos] != "F":
            return None
        self.pos = pos + 1
        return pos

    def r_strings(self):
        start = self.pos
        if self.cls[start] not in ("S", "F"):
            return None
        key = -1 - start
        m = self.memo.get(key)
        if m is not None:
            self.pos = m[1]
            return m[0]
        node = self.mark(self._strings(), start)
        self.memo[key] = (node, self.pos)
        return node

    def memo_put(self, key, value):
        self.memo[key] = (value, self.pos)
        return value

    # action_helpers.c
    def raise_error(self, message):
        raise SyntaxError(message)

    def singleton_seq(self, x):
        return [x]

    def seq_insert_in_front(self, x, seq):
        return [x] + seq if seq else [x]

    def seq_append_to_end(self, seq, x):
        return seq + [x] if seq else [x]

    def seq_flatten(self, seqs):
        out = []
        for seq in seqs or ():
            if seq is None:
                continue
            out.extend(seq)
        return out

    def join_sequences(self, x, y):
        return (x or []) + (y or [])

    def join_names_with_dot(self, first, second):
        node = _name(first.id + "." + second.id, _Load)
        node.lineno, node.col_offset = first.lineno, first.col_offset
        node.end_lineno, node.end_col_offset = second.end_lineno, second.end_col_offset
        return node

    def seq_count_dots(self, seq):
        return sum(len(self.text[i]) for i in seq or ())

    def alias_for_star(self, start):
        return self.at(a.alias("*", None), start)

    def map_names_to_ids(self, seq):
        return [n.id for n in seq or ()]

    def dummy_name(self):
        return _DUMMY

    def cmpop_expr_pair(self, op, expr):
        return (op, expr)

    def get_cmpops(self, seq):
        return [x[0] for x in seq or ()]

    def get_exprs(self, seq):
        return [x[1] for x in seq or ()]

    def set_expr_context(self, node, ctx):
        # Copy, never mutate: memoized nodes can be shared by other alternatives.
        k = type(node)
        if k is _Name:
            new = _name(node.id, ctx)
        elif k is _Tuple or k is _List:
            new = _new(k)
            new.elts = [self.set_expr_context(x, ctx) for x in node.elts]
            new.ctx = ctx
        elif k is _Subscript:
            new = _new(k)
            new.value, new.slice, new.ctx = node.value, node.slice, ctx
        elif k is _Attribute:
            new = _new(k)
            new.value, new.attr, new.ctx = node.value, node.attr, ctx
        elif k is _Starred:
            new = _new(k)
            new.value, new.ctx = self.set_expr_context(node.value, ctx), ctx
        else:
            return node
        return _copy(node, new)

    def key_value_pair(self, key, value):
        return (key, value)

    def get_keys(self, seq):
        return [x[0] for x in seq or ()]

    def get_values(self, seq):
        return [x[1] for x in seq or ()]

    key_pattern_pair = key_value_pair
    get_pattern_keys = get_keys
    get_patterns = get_values

    def name_default_pair(self, arg, value, comment):
        return (arg, value)

    def add_type_comment_to_arg(self, arg, comment):
        return arg

    def slash_with_default(self, plain, pairs):
        return (plain, pairs)

    def star_etc(self, vararg, kwonly, kwarg):
        return (vararg, kwonly, kwarg)

    def empty_arguments(self):
        return a.arguments([], [], None, [], [], None, [])

    def make_arguments(self, slash_plain, slash_default, plain, defaults, star):
        if slash_plain:
            posonly = slash_plain
        elif slash_default:
            posonly = (slash_default[0] or []) + [x[0] for x in slash_default[1]]
        else:
            posonly = []
        args = (plain or []) + [x[0] for x in defaults or ()]
        values = [x[1] for x in defaults or ()]
        if slash_default:
            values = [x[1] for x in slash_default[1]] + values
        vararg = kwarg = None
        kwonly, kw_defaults = [], []
        if star:
            vararg, pairs, kwarg = star
            kwonly = [x[0] for x in pairs or ()]
            kw_defaults = [x[1] for x in pairs or ()]
        return a.arguments(posonly, args, vararg, kwonly, kw_defaults, kwarg, values)

    def keyword_or_starred(self, element, is_keyword):
        return (element, is_keyword)

    def seq_extract_starred_exprs(self, seq):
        return [x[0] for x in seq or () if not x[1]]

    def seq_delete_starred_exprs(self, seq):
        return [x[0] for x in seq or () if x[1]]

    def collect_call_seqs(self, args, kwargs, start):
        if kwargs is None:
            return self.at(a.Call(_DUMMY, args, []), start)
        starred = self.seq_extract_starred_exprs(kwargs)
        return self.at(
            a.Call(_DUMMY, args + starred, self.seq_delete_starred_exprs(kwargs)), start
        )

    def augoperator(self, op):
        return op

    def check_barry_as_flufl(self, token):
        return False

    def checked_future_import(self, module, names, level, start):
        return self.at(a.ImportFrom(module, names, level), start)

    def class_def_decorators(self, decorators, node):
        node.decorator_list = decorators
        return node

    function_def_decorators = class_def_decorators

    def interactive_exit(self):
        return None

    def make_module(self, body):
        return a.Module(body or [], [])

    def ensure_real(self, node):
        if isinstance(node.value, complex):
            raise SyntaxError("real number required in complex literal")
        return node

    def ensure_imaginary(self, node):
        if not isinstance(node.value, complex):
            raise SyntaxError("imaginary number required in complex literal")
        return node

    # string_parser.c: adjacent literals form one node.
    def _strings(self):
        parts = []
        formatted = False
        kind = None
        binary = None
        while True:
            if self.cls[self.pos] not in ("S", "F"):
                break
            text = self.text[self.pos]
            q = _quote(text)
            prefix = text[:q].lower()
            if binary is None:
                binary = "b" in prefix
            elif binary != ("b" in prefix):
                raise SyntaxError("cannot mix bytes and nonbytes literals")
            width = 3 if text[q : q + 3] == text[q] * 3 else 1
            body = text[q + width : -width]
            if "f" in prefix:
                formatted = True
                formatter = _FString(
                    body, "r" in prefix, self.tokens[self.pos], q + width, width == 3
                )
                parts.extend(formatter.parts(0))
            else:
                value = _decode(body, "r" in prefix, binary)
                self.pos += 1
                part_kind = "u" if text[:q] == "u" else None
                if not parts and not formatted:
                    kind = part_kind
                    if self.cls[self.pos] not in ("S", "F"):
                        return _constant(value, kind)
                parts.append(self.mark(_constant(value, part_kind), self.pos - 1))
                continue
            self.pos += 1
        if not formatted:
            values = [part.value for part in parts]
            return _constant((b"" if binary else "").join(values), kind)
        return _joined_str(_joined(parts))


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
                if code > 0x10FFFF:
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


_PARSER = []


def _parser():
    # ast_parser imports this module, so bind its Parser on first use.
    if not _PARSER:
        from ast_parser import Parser

        _PARSER.append(Parser)
    return _PARSER[0]


def _field_expr(source, row, col):
    # One f-string field in parentheses, which allow line breaks and indentation.
    parser = _parser().from_source(source, row, col)
    parser.pos = 1
    value = None
    if parser.text[0] == "(":
        value = parser.r_yield_expr() if parser.cls[1] == "yield" else None
        value = value or parser.r_star_expressions()
    if value is None or parser.tok(")") is None:
        parser.fail()
    return value


def _plain_name(data, start, end):
    # An ASCII identifier that is not a keyword, as the whole field text.
    if start >= end or _NAMES[data[start]] != 2:
        return None
    for i in range(start, end):
        if data[i] > 127 or not _NAMES[data[i]]:
            return None
    text = data[start:end].decode()
    if text in _parser().keywords:
        return None
    return _name(text, _Load)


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
        start = self.offset
        self.offset = offset
        if offset > start:
            nl = self.data.rfind(b"\n", start, offset)
            if nl < 0:
                self.col += offset - start
            else:
                self.line += self.data.count(b"\n", start, offset)
                self.col = offset - nl - 1
        return self.line, self.col

    def mark(self, node, begin, end):
        node.lineno, node.col_offset = begin
        node.end_lineno, node.end_col_offset = self.location(end)
        return node

    def parts(self, depth):
        result = []
        start = self.pos
        data = self.data
        size = self.size
        while self.pos < size:
            i = self.pos
            # Jump to the next brace; literal text never needs a closer look.
            j = data.find(b"{", i, size)
            k = data.find(b"}", i, size)
            if j < 0 and k < 0:
                self.pos = size
                break
            self.pos = j if k < 0 or 0 <= j < k else k
            c = data[self.pos]
            stop = self.pos
            if depth and not self.triple and c == 125 and data[stop - 1] == 10:
                stop -= 1
            literal = _decode(data[start:stop].decode(), self.raw, False)
            if not depth and data[self.pos + 1] == c:
                self.pos += 2
                node = _constant(literal + chr(c), None)
                result.append(self.mark(node, self.location(start), self.pos))
            else:
                if literal:
                    node = _constant(literal, None)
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
            literal = _decode(data[start : self.pos].decode(), self.raw, False)
            result.append(self.mark(_constant(literal, None), self.location(start), self.pos))
        return _joined(result)

    def separator(self, i):
        self.debug_bang = None
        # Skip nested dictionaries, slices, strings, comparisons and comments.
        data = self.data
        depth = 0
        while i < self.size:
            c = data[i]
            if c in b"'\"":
                prefix = data[max(0, i - 2) : i].lower()
                i = _string(data, i, self.size, prefix.endswith(b"f") or prefix == b"fr")
                continue
            if c == 35:
                i = data.find(b"\n", i)
                if i < 0:
                    break
                continue
            if c in b"!=<>":
                if data[i + 1] == 61:
                    # CPython 3.12 remembers the last field-level bang for debug text.
                    if not depth and c == 33:
                        self.debug_bang = i
                    i += 2
                    continue
                if not depth and c != 60 and c != 62:
                    return i
                i += 1
                continue
            if not depth and c in b"}:":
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
            elif data[i : i + 2] == b"\\\n":
                i += 2
            else:
                return i

    def field(self, result, depth):
        data = self.data
        begin = self.location(self.pos)
        start = self.pos + 1
        end = self.separator(start)
        row, col = begin
        value = _plain_name(data, start, end)
        if value is not None:
            # A lone name needs no parser; it covers the field text exactly.
            value.lineno = value.end_lineno = row
            value.col_offset = col + 1
            value.end_col_offset = col + 1 + end - start
        else:
            value = _field_expr(b"(" + data[start:end] + b")", row, col)
        debug = data[end] == 61
        if debug:
            end = self.skip_space(end + 1)
            text_end = self.debug_bang if self.debug_bang and data[end] == 58 else end
            literal = data[start:text_end].decode()
            if "#" in literal:
                literal = "\n".join(line.split("#", 1)[0] for line in literal.split("\n"))
            result.append(self.mark(_constant(literal, None), self.location(start), end))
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
            spec = self.mark(_joined_str(parts), colon, stop)
            self.pos += 1
        elif data[end] != 125:
            raise SyntaxError("expected '}' in f-string")
        elif debug and conversion == -1:
            conversion = ord("r")
        result.append(self.mark(_formatted_value(value, conversion, spec), begin, self.pos))
