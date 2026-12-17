"""Python syntax trees. Parsing does not execute source code."""


class AST:
    _fields = __match_args__ = ()
    _attributes = ()

    def __init__(self, *args, **kwargs):
        fields = self._fields
        if len(args) > len(fields):
            raise TypeError("too many positional arguments")
        for index, value in enumerate(args):
            name = fields[index]
            if name in kwargs:
                raise TypeError("multiple values for " + name)
            setattr(self, name, value)
        for name, value in kwargs.items():
            setattr(self, name, value)


_LOCATION = ("lineno", "col_offset", "end_lineno", "end_col_offset")


def _node(name, parent, fields="", located=False):
    attrs = {"__module__": __name__}
    if fields:
        names = []
        for field in fields.split():
            if field.endswith("?"):
                field = field[:-1]
                attrs[field] = None
            names.append(field)
        attrs["_fields"] = attrs["__match_args__"] = tuple(names)
    if located:
        attrs["_attributes"] = _LOCATION
        attrs["end_lineno"] = attrs["end_col_offset"] = None
    return type(name, (parent,), attrs)


# Python 3.12 node schema, in constructor order. Optional fields default to None.
mod = _node("mod", AST)
Module = _node("Module", mod, "body type_ignores")
Interactive = _node("Interactive", mod, "body")
Expression = _node("Expression", mod, "body")
FunctionType = _node("FunctionType", mod, "argtypes returns")
Suite = _node("Suite", mod)

stmt = _node("stmt", AST, located=True)
_FUNCTION = "name args body decorator_list returns? type_comment? type_params"
FunctionDef = _node("FunctionDef", stmt, _FUNCTION)
AsyncFunctionDef = _node("AsyncFunctionDef", stmt, _FUNCTION)
ClassDef = _node("ClassDef", stmt, "name bases keywords body decorator_list type_params")
Return = _node("Return", stmt, "value?")
Delete = _node("Delete", stmt, "targets")
Assign = _node("Assign", stmt, "targets value type_comment?")
TypeAlias = _node("TypeAlias", stmt, "name type_params value")
AugAssign = _node("AugAssign", stmt, "target op value")
AnnAssign = _node("AnnAssign", stmt, "target annotation value? simple")
For = _node("For", stmt, "target iter body orelse type_comment?")
AsyncFor = _node("AsyncFor", stmt, "target iter body orelse type_comment?")
While = _node("While", stmt, "test body orelse")
If = _node("If", stmt, "test body orelse")
With = _node("With", stmt, "items body type_comment?")
AsyncWith = _node("AsyncWith", stmt, "items body type_comment?")
Match = _node("Match", stmt, "subject cases")
Raise = _node("Raise", stmt, "exc? cause?")
Try = _node("Try", stmt, "body handlers orelse finalbody")
TryStar = _node("TryStar", stmt, "body handlers orelse finalbody")
Assert = _node("Assert", stmt, "test msg?")
Import = _node("Import", stmt, "names")
ImportFrom = _node("ImportFrom", stmt, "module? names level?")
Global = _node("Global", stmt, "names")
Nonlocal = _node("Nonlocal", stmt, "names")
Expr = _node("Expr", stmt, "value")
Pass = _node("Pass", stmt)
Break = _node("Break", stmt)
Continue = _node("Continue", stmt)

expr = _node("expr", AST, located=True)
BoolOp = _node("BoolOp", expr, "op values")
NamedExpr = _node("NamedExpr", expr, "target value")
BinOp = _node("BinOp", expr, "left op right")
UnaryOp = _node("UnaryOp", expr, "op operand")
Lambda = _node("Lambda", expr, "args body")
IfExp = _node("IfExp", expr, "test body orelse")
Dict = _node("Dict", expr, "keys values")
Set = _node("Set", expr, "elts")
ListComp = _node("ListComp", expr, "elt generators")
SetComp = _node("SetComp", expr, "elt generators")
DictComp = _node("DictComp", expr, "key value generators")
GeneratorExp = _node("GeneratorExp", expr, "elt generators")
Await = _node("Await", expr, "value")
Yield = _node("Yield", expr, "value?")
YieldFrom = _node("YieldFrom", expr, "value")
Compare = _node("Compare", expr, "left ops comparators")
Call = _node("Call", expr, "func args keywords")
FormattedValue = _node("FormattedValue", expr, "value conversion format_spec?")
JoinedStr = _node("JoinedStr", expr, "values")


class Constant(expr):
    _fields = __match_args__ = ("value", "kind")
    kind = None

    # Python 3.12 still exposes the old Num and Str attributes.
    @property
    def n(self):
        return self.value

    @n.setter
    def n(self, value):
        self.value = value

    s = n


Attribute = _node("Attribute", expr, "value attr ctx")
Subscript = _node("Subscript", expr, "value slice ctx")
Starred = _node("Starred", expr, "value ctx")
Name = _node("Name", expr, "id ctx")
List = _node("List", expr, "elts ctx")
Tuple = _node("Tuple", expr, "elts ctx")
Slice = _node("Slice", expr, "lower? upper? step?")

expr_context = _node("expr_context", AST)
Load = _node("Load", expr_context)
Store = _node("Store", expr_context)
Del = _node("Del", expr_context)
AugLoad = _node("AugLoad", expr_context)
AugStore = _node("AugStore", expr_context)
Param = _node("Param", expr_context)

boolop = _node("boolop", AST)
And = _node("And", boolop)
Or = _node("Or", boolop)

operator = _node("operator", AST)
Add = _node("Add", operator)
Sub = _node("Sub", operator)
Mult = _node("Mult", operator)
MatMult = _node("MatMult", operator)
Div = _node("Div", operator)
Mod = _node("Mod", operator)
Pow = _node("Pow", operator)
LShift = _node("LShift", operator)
RShift = _node("RShift", operator)
BitOr = _node("BitOr", operator)
BitXor = _node("BitXor", operator)
BitAnd = _node("BitAnd", operator)
FloorDiv = _node("FloorDiv", operator)

unaryop = _node("unaryop", AST)
Invert = _node("Invert", unaryop)
Not = _node("Not", unaryop)
UAdd = _node("UAdd", unaryop)
USub = _node("USub", unaryop)

cmpop = _node("cmpop", AST)
Eq = _node("Eq", cmpop)
NotEq = _node("NotEq", cmpop)
Lt = _node("Lt", cmpop)
LtE = _node("LtE", cmpop)
Gt = _node("Gt", cmpop)
GtE = _node("GtE", cmpop)
Is = _node("Is", cmpop)
IsNot = _node("IsNot", cmpop)
In = _node("In", cmpop)
NotIn = _node("NotIn", cmpop)

comprehension = _node("comprehension", AST, "target iter ifs is_async")

excepthandler = _node("excepthandler", AST, located=True)
ExceptHandler = _node("ExceptHandler", excepthandler, "type? name? body")

arguments = _node(
    "arguments", AST, "posonlyargs args vararg? kwonlyargs kw_defaults kwarg? defaults"
)

arg = _node("arg", AST, "arg annotation? type_comment?", located=True)

keyword = _node("keyword", AST, "arg? value", located=True)

alias = _node("alias", AST, "name asname?", located=True)

withitem = _node("withitem", AST, "context_expr optional_vars?")

match_case = _node("match_case", AST, "pattern guard? body")

pattern = _node("pattern", AST, located=True)
MatchValue = _node("MatchValue", pattern, "value")
MatchSingleton = _node("MatchSingleton", pattern, "value")
MatchSequence = _node("MatchSequence", pattern, "patterns")
MatchMapping = _node("MatchMapping", pattern, "keys patterns rest?")
MatchClass = _node("MatchClass", pattern, "cls patterns kwd_attrs kwd_patterns")
MatchStar = _node("MatchStar", pattern, "name?")
MatchAs = _node("MatchAs", pattern, "pattern? name?")
MatchOr = _node("MatchOr", pattern, "patterns")

type_ignore = _node("type_ignore", AST)
TypeIgnore = _node("TypeIgnore", type_ignore, "lineno tag")

type_param = _node("type_param", AST, located=True)
TypeVar = _node("TypeVar", type_param, "name bound?")
ParamSpec = _node("ParamSpec", type_param, "name")
TypeVarTuple = _node("TypeVarTuple", type_param, "name")

slice = _node("slice", AST)


def _source_encoding(source):
    import re

    # Only a blank or comment line lets the second line declare the encoding.
    start = 0
    for _ in range(2):
        end = source.find(b"\n", start)
        if end < 0:
            end = len(source)
        line = source[start:end].lstrip(b" \t\f")
        if line:
            if not line.startswith(b"#"):
                break
            cookie = re.search(b"coding[:=][ \t]*([-_.a-zA-Z0-9]+)", line)
            if cookie:
                return cookie.group(1).decode()
        start = end + 1
    return "utf-8"


def _decode_source(source):
    import re

    source = bytes(source)
    bom = source.startswith(b"\xef\xbb\xbf")
    if bom:
        source = source[3:]
    if b"\r" in source:
        source = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    encoding = _source_encoding(source)
    name = encoding.lower().replace("_", "-")
    # The tokenizer checks the BOM before resolving codec aliases such as utf8.
    if name == "utf-8" or name.startswith("utf-8-"):
        name = "utf-8"
    elif bom:
        raise SyntaxError("encoding problem: " + encoding + " with BOM")
    elif name in (
        "latin-1",
        "latin1",
        "latin",
        "l1",
        "iso-8859-1",
        "iso-latin-1",
        "iso8859-1",
        "iso8859",
        "iso-ir-100",
        "8859",
        "cp819",
        "ibm819",
        "csisolatin1",
    ) or name.startswith(("latin-1-", "iso-8859-1-", "iso-latin-1-")):
        return "".join(chr(c) for c in source)
    elif name in (
        "ascii",
        "us-ascii",
        "us",
        "646",
        "cp367",
        "ibm367",
        "csascii",
        "iso646-us",
        "iso-ir-6",
        "iso-646.irv-1991",
        "ansi-x3.4-1968",
        "ansi-x3-4-1968",
        "ansi-x3.4-1986",
    ):
        if re.search(b"[\x80-\xff]", source):
            raise SyntaxError("invalid ASCII source")
    elif name not in ("utf8", "utf", "u8", "utf8-ucs2", "utf8-ucs4", "cp65001"):
        raise SyntaxError("unknown encoding: " + encoding)

    # MicroPython checks continuation bytes but allows overlong forms, surrogates
    # and code points above U+10FFFF.
    if re.search(
        b"[\xc0\xc1\xf5-\xff]|\xe0[\x80-\x9f]|\xed[\xa0-\xbf]|\xf0[\x80-\x8f]|\xf4[\x90-\xbf]",
        source,
    ):
        raise SyntaxError("invalid UTF-8 source")
    try:
        return source.decode("utf-8")
    except UnicodeError:
        raise SyntaxError("invalid UTF-8 source")


def parse(source, filename="<unknown>", mode="exec", *, type_comments=False, feature_version=None):
    if isinstance(source, AST):
        return source
    if isinstance(source, (bytes, bytearray)):
        source = _decode_source(source)
    if not isinstance(source, str):
        raise TypeError("expected text or bytes")
    if "\x00" in source:
        raise SyntaxError("source code cannot contain null bytes")
    if feature_version is not None and ("async" in source or "await" in source):
        import ast_versions

        if ast_versions.legacy(feature_version):
            return ast_versions.parse_legacy(source, mode, feature_version, type_comments)
    if mode == "eval":
        import ast_expressions

        tree = ast_expressions.parse(source)
    elif mode in ("exec", "single", "func_type"):
        import ast_statements

        tree = ast_statements.parse(source, mode)
    else:
        raise ValueError("invalid parse mode")
    if feature_version is not None:
        import ast_versions

        ast_versions.validate(tree, source, feature_version)
    if type_comments:
        import ast_comments

        tree = ast_comments.apply(tree, source)
    return tree


def unparse(node):
    import ast_unparse

    return ast_unparse.unparse(node)


_MISSING = object()


def iter_fields(node):
    for field in node._fields:
        value = getattr(node, field, _MISSING)
        if value is not _MISSING:
            yield field, value


def iter_child_nodes(node):
    for _, value in iter_fields(node):
        if isinstance(value, AST):
            yield value
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, AST):
                    yield item


def walk(node):
    level = [node]
    while level:
        children = []
        for current in level:
            # Queue children before yielding, even if the caller edits this node.
            # Avoid a generator and a pair allocation for every field.
            for field in current._fields:
                value = getattr(current, field, None)
                if isinstance(value, AST):
                    children.append(value)
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, AST):
                            children.append(item)
            yield current
        level = children


_CONSTANT_VISITS = {
    bool: "visit_NameConstant",
    type(None): "visit_NameConstant",
    int: "visit_Num",
    float: "visit_Num",
    complex: "visit_Num",
    str: "visit_Str",
    bytes: "visit_Bytes",
    type(...): "visit_Ellipsis",
}


class NodeVisitor:
    def visit(self, node):
        method = getattr(self, "visit_" + type(node).__name__, self.generic_visit)
        return method(node)

    def visit_Constant(self, node):
        value = node.value
        name = _CONSTANT_VISITS.get(type(value))
        if name is None:
            for cls, candidate in _CONSTANT_VISITS.items():
                if isinstance(value, cls):
                    name = candidate
                    break
        if name is not None:
            return getattr(self, name, self.generic_visit)(node)
        return self.generic_visit(node)

    def generic_visit(self, node):
        for child in iter_child_nodes(node):
            self.visit(child)


class NodeTransformer(NodeVisitor):
    def generic_visit(self, node):
        for name, value in iter_fields(node):
            if isinstance(value, list):
                items = []
                for item in value:
                    if isinstance(item, AST):
                        item = self.visit(item)
                        if item is None:
                            continue
                        if not isinstance(item, AST):
                            items.extend(item)
                            continue
                    items.append(item)
                value[:] = items
            elif isinstance(value, AST):
                new = self.visit(value)
                if new is None:
                    delattr(node, name)
                else:
                    setattr(node, name, new)
        return node


def copy_location(new_node, old_node):
    for name in _LOCATION:
        if name in old_node._attributes and name in new_node._attributes:
            value = getattr(old_node, name, _MISSING)
            if value is not _MISSING and (value is not None or name.startswith("end_")):
                setattr(new_node, name, value)
    return new_node


def fix_missing_locations(node):
    def fill(current, inherited):
        if current._attributes:
            inherited = list(inherited)
            for index, name in enumerate(_LOCATION):
                if name not in current._attributes:
                    continue
                value = getattr(current, name, _MISSING)
                if value is _MISSING or (index >= 2 and value is None):
                    setattr(current, name, inherited[index])
                else:
                    inherited[index] = value
        for child in iter_child_nodes(current):
            fill(child, inherited)

    fill(node, (1, 0, 1, 0))
    return node


def increment_lineno(node, n=1):
    for current in walk(node):
        if isinstance(current, TypeIgnore):
            current.lineno = getattr(current, "lineno", 0) + n
            continue
        if "lineno" in current._attributes:
            current.lineno = getattr(current, "lineno", 0) + n
        if "end_lineno" in current._attributes:
            end = getattr(current, "end_lineno", 0)
            if end is not None:
                current.end_lineno = end + n
    return node


def get_source_segment(source, node, *, padded=False):
    start, col, end, stop = [getattr(node, key, None) for key in _LOCATION]
    if None in (start, col, end, stop):
        return None
    # Column offsets are UTF-8 bytes. Preserve CRLF in multi-line segments.
    data = source.encode("utf-8")
    offsets = [0]
    for i, ch in enumerate(data):
        if len(offsets) >= end:
            break
        if ch == 10 or (ch == 13 and data[i + 1 : i + 2] != b"\n"):
            offsets.append(i + 1)
    first = offsets[start - 1]
    segment = data[first + col : offsets[end - 1] + stop].decode("utf-8")
    if padded and start != end:
        prefix = data[first : first + col].decode("utf-8")
        padding = "".join(c if c in "\t\f" else " " for c in prefix)
        return padding + segment
    return segment


def dump(node, annotate_fields=True, include_attributes=False, *, indent=None):
    if not isinstance(node, AST):
        raise TypeError("expected AST")
    if indent is not None and not isinstance(indent, str):
        indent = " " * indent
    # Join once: building a string per subtree repeatedly copies its descendants.
    parts = []
    append = parts.append
    separators = []

    def render(value, depth):
        if indent is not None and depth == len(separators):
            pad = "\n" + indent * (depth + 1)
            separators.append((pad, "," + pad))
        if isinstance(value, AST):
            cls = type(value)
            append(cls.__name__)
            append("(")
            names = value._fields
            count = len(names)
            if include_attributes and value._attributes:
                # Never extend a custom node's mutable _fields in place.
                names = tuple(names) + tuple(value._attributes)
            if not names:
                append(")")
                return True
            named = annotate_fields
            simple = True
            size = 0
            # Only short nodes with simple children can stay on one line.
            if indent is not None:
                marks = []
            for key in names:
                child = getattr(value, key, _MISSING)
                if child is _MISSING or (child is None and getattr(cls, key, False) is None):
                    named = True
                    continue
                if indent is not None:
                    if size < 3:
                        marks.append(len(parts))
                    append(separators[depth][1 if size else 0])
                elif size:
                    append(", ")
                size += 1
                # A skipped field already forced keyword notation.
                if named or size > count:
                    append(key)
                    append("=")
                # Render integer positions without a recursive call.
                if include_attributes and type(child) is int:
                    append(repr(child))
                else:
                    leaf = render(child, depth + 1)
                    simple = simple and leaf
            if indent is not None and simple and 0 < size <= 3:
                parts[marks[0]] = ""
                for pos in marks[1:]:
                    parts[pos] = ", "
            append(")")
            return not size
        if isinstance(value, list):
            append("[")
            for i, item in enumerate(value):
                if indent is not None:
                    append(separators[depth][1 if i else 0])
                elif i:
                    append(", ")
                render(item, depth + 1)
            append("]")
            return not value
        append(repr(value))
        return True

    render(node, 0)
    return "".join(parts)


def get_docstring(node, clean=True):
    if not isinstance(node, (Module, ClassDef, FunctionDef, AsyncFunctionDef)):
        raise TypeError("node cannot have a docstring")
    if not node.body or not isinstance(node.body[0], Expr):
        return None
    value = node.body[0].value
    if not isinstance(value, Constant) or not isinstance(value.value, str):
        return None
    if not clean:
        return value.value
    lines = value.value.split("\n")
    margin = None
    for i, line in enumerate(lines):
        # MicroPython strings lack expandtabs().
        parts = line.split("\t")
        line = parts[0]
        for part in parts[1:]:
            line += " " * (8 - len(line) % 8) + part
        stripped = line.lstrip()
        lines[i] = line if i else stripped
        if i and stripped:
            spaces = len(line) - len(stripped)
            if margin is None or spaces < margin:
                margin = spaces
    if margin:
        lines[1:] = [line[margin:] for line in lines[1:]]
    return "\n".join(lines).strip("\n")


def _number(node):
    if isinstance(node, Constant) and type(node.value) in (int, float, complex):
        return node.value
    raise ValueError("expected number")


def _signed_number(node):
    if isinstance(node, UnaryOp) and isinstance(node.op, (UAdd, USub)):
        value = _number(node.operand)
        return -value if isinstance(node.op, USub) else value
    return _number(node)


def _literal(node):
    if isinstance(node, Constant):
        return node.value
    if isinstance(node, Tuple):
        return tuple(_literal(item) for item in node.elts)
    if isinstance(node, List):
        return [_literal(item) for item in node.elts]
    if isinstance(node, Set):
        return {_literal(item) for item in node.elts}
    if isinstance(node, Dict) and len(node.keys) == len(node.values):
        return {_literal(k): _literal(v) for k, v in zip(node.keys, node.values)}
    if (
        isinstance(node, Call)
        and isinstance(node.func, Name)
        and node.func.id == "set"
        and not node.args
        and not node.keywords
    ):
        return set()
    if isinstance(node, BinOp) and isinstance(node.op, (Add, Sub)):
        left = _signed_number(node.left)
        right = _number(node.right)
        if isinstance(left, (int, float)) and isinstance(right, complex):
            return left + right if isinstance(node.op, Add) else left - right
    return _signed_number(node)


def literal_eval(node_or_string):
    if isinstance(node_or_string, str):
        node_or_string = parse(node_or_string.lstrip(" \t"), mode="eval")
    if isinstance(node_or_string, Expression):
        node_or_string = node_or_string.body
    return _literal(node_or_string)
