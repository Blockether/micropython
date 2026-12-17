"""Render Python ASTs without reading or evaluating the original source."""

# Higher precedence binds tighter. At equal precedence only the associative
# side may omit parentheses, even for addition (operands can overload it).
_BINARY = {
    "BitOr": ("|", 7),
    "BitXor": ("^", 8),
    "BitAnd": ("&", 9),
    "LShift": ("<<", 10),
    "RShift": (">>", 10),
    "Add": ("+", 11),
    "Sub": ("-", 11),
    "Mult": ("*", 12),
    "MatMult": ("@", 12),
    "Div": ("/", 12),
    "Mod": ("%", 12),
    "FloorDiv": ("//", 12),
    "Pow": ("**", 14),
}
_UNARY = {"Invert": "~", "Not": "not ", "UAdd": "+", "USub": "-"}
_COMPARE = {
    "Eq": "==",
    "NotEq": "!=",
    "Lt": "<",
    "LtE": "<=",
    "Gt": ">",
    "GtE": ">=",
    "Is": "is",
    "IsNot": "is not",
    "In": "in",
    "NotIn": "not in",
}


def _kind(node):
    return type(node).__name__


def _join(nodes):
    return ", ".join(_text(n) for n in nodes)


def _pair(key, value):
    if key is None:
        return "**" + _text(value, 7)
    return _text(key) + ": " + _text(value)


def _type_comment(node, ignores=None):
    if ignores and getattr(node, "lineno", None) in ignores:
        return " # type: ignore" + ignores[node.lineno]
    value = getattr(node, "type_comment", None)
    return " # type: " + value if value is not None else ""


def _parameter(arg, default=None):
    text = _text(arg) + ("=" + _text(default) if default else "")
    comment = _type_comment(arg)
    # The comma must precede the comment, including on the last parameter.
    return text + "," + comment + "\n" if comment else text + ","


def _arguments(node):
    args = node.posonlyargs + node.args
    start = len(args) - len(node.defaults)
    parts = []
    for i, arg in enumerate(args):
        parts.append(_parameter(arg, node.defaults[i - start] if i >= start else None))
        if i + 1 == len(node.posonlyargs):
            parts.append("/,")
    if node.vararg:
        parts.append("*" + _parameter(node.vararg))
    elif node.kwonlyargs:
        parts.append("*,")
    for arg, default in zip(node.kwonlyargs, node.kw_defaults):
        parts.append(_parameter(arg, default))
    if node.kwarg:
        parts.append("**" + _parameter(node.kwarg))
    return " ".join(parts).rstrip(",")


def _formatted(node):
    # CPython wraps conditionals and lambdas: TEST + 1.
    value = _text(node.value, 3)
    if value.startswith("{"):
        value = " " + value
    if node.conversion != -1:
        value += "!" + chr(node.conversion)
    if node.format_spec:
        value += ":" + _fbody(node.format_spec, spec=True)
    return "{" + value + "}"


def _fbody(node, spec=False):
    parts = []
    for item in node.values:
        if _kind(item) == "Constant":
            if not spec and getattr(item, "kind", None) == "u":
                # Only a separate adjacent literal can carry the u prefix.
                parts.append('" ' + _text(item) + ' f"')
                continue
            text = repr(item.value)[1:-1]
            if spec:
                # Doubled braces here open a nested field or close this one.
                text = text.replace("{", r"\x7b").replace("}", r"\x7d")
            else:
                text = text.replace("{", "{{").replace("}", "}}")
            parts.append(text.replace('"', r"\""))
        else:
            parts.append(_formatted(item))
    return "".join(parts)


def _text(n, minimum=0):
    k = _kind(n)
    if k == "Name":
        return n.id
    if k == "Constant":
        if n.value is Ellipsis:
            return "..."
        text = repr(n.value)
        if type(n.value) in (float, complex):
            text = text.replace("inf", "1e1000")
        # Edited constants can carry a sign. It binds less tightly than power.
        if minimum > 13 and text.startswith("-"):
            return "(" + text + ")"
        return ("u" if getattr(n, "kind", None) == "u" else "") + text
    if k == "Attribute":
        base = _text(n.value, 16)
        if _kind(n.value) == "Constant" and type(n.value.value) in (int, bool):
            base += " "
        return base + "." + n.attr
    if k == "Slice":
        lower = _text(n.lower) if n.lower else ""
        upper = _text(n.upper) if n.upper else ""
        return lower + ":" + upper + (":" + _text(n.step) if n.step else "")
    if k == "Subscript":
        index = _text(n.slice)
        if _kind(n.slice) == "Tuple" and n.slice.elts:
            index = index[1:-1]
        return _text(n.value, 16) + "[" + index + "]"
    if k == "Starred":
        return "*" + _text(n.value, 7)
    if k == "List":
        return "[" + _join(n.elts) + "]"
    if k == "Tuple":
        return "(" + _join(n.elts) + (",)" if len(n.elts) == 1 else ")")
    if k == "Set":
        return "{" + (_join(n.elts) if n.elts else "*()") + "}"
    if k == "Dict":
        return "{" + ", ".join(_pair(a, b) for a, b in zip(n.keys, n.values)) + "}"
    if k == "Call":
        if len(n.args) == 1 and not n.keywords and _kind(n.args[0]) == "GeneratorExp":
            return _text(n.func, 16) + _text(n.args[0])
        return _text(n.func, 16) + "(" + _join(n.args + n.keywords) + ")"
    if k == "keyword":
        return (n.arg + "=" if n.arg else "**") + _text(n.value)
    if k == "arguments":
        return _arguments(n)
    if k == "arg":
        return n.arg + (": " + _text(n.annotation) if n.annotation else "")
    if k in ("JoinedStr", "FormattedValue"):
        body = _fbody(n) if k == "JoinedStr" else _formatted(n)
        # Python 3.12 allows the same quote inside a replacement field.
        # CPython prefers single quotes when the body has no quote.
        quote = "'" if "'" not in body and '"' not in body else '"'
        return "f" + quote + body + quote
    if k == "comprehension":
        prefix = " async" if n.is_async else ""
        tests = "".join(" if " + _text(test, 3) for test in n.ifs)
        return prefix + " for " + _text(n.target) + " in " + _text(n.iter, 3) + tests
    if k in ("ListComp", "DictComp", "SetComp", "GeneratorExp"):
        brackets = "[]" if k == "ListComp" else "()" if k == "GeneratorExp" else "{}"
        first = _pair(n.key, n.value) if k == "DictComp" else _text(n.elt)
        return brackets[0] + first + "".join(_text(g) for g in n.generators) + brackets[1]
    if k == "NamedExpr":
        return "(" + _text(n.target) + " := " + _text(n.value) + ")"
    if k == "YieldFrom":
        return "(yield from " + _text(n.value, 16) + ")"
    if k == "Yield":
        return "(yield " + _text(n.value, 16) + ")" if n.value else "(yield)"
    if k == "alias":
        return n.name + (" as " + n.asname if n.asname else "")
    if k == "withitem":
        return _text(n.context_expr) + (" as " + _text(n.optional_vars) if n.optional_vars else "")
    if k == "TypeVar":
        return n.name + (": " + _text(n.bound) if n.bound else "")
    if k in ("TypeVarTuple", "ParamSpec"):
        return ("*" if k == "TypeVarTuple" else "**") + n.name
    if k.startswith("Match"):
        return _pattern(n)
    if k == "BinOp":
        op, prec = _BINARY[_kind(n.op)]
        left = _text(n.left, prec + 1 if op == "**" else prec)
        right = _text(n.right, prec if op == "**" else prec + 1)
        text = left + " " + op + " " + right
    elif k == "UnaryOp":
        op = _UNARY[_kind(n.op)]
        prec = 5 if op == "not " else 13
        text = op + _text(n.operand, prec)
    elif k == "BoolOp":
        op, prec = (" and ", 4) if _kind(n.op) == "And" else (" or ", 3)
        text = op.join(_text(item, prec + 1) for item in n.values)
    elif k == "Compare":
        prec = 6
        parts = [_text(n.left, 7)]
        for op, value in zip(n.ops, n.comparators):
            parts.extend((_COMPARE[_kind(op)], _text(value, 7)))
        text = " ".join(parts)
    elif k == "Await":
        prec = 15
        text = "await " + _text(n.value, 16)
    elif k == "IfExp":
        prec = 2
        text = _text(n.body, 3) + " if " + _text(n.test, 3) + " else " + _text(n.orelse, 1)
    elif k == "Lambda":
        prec = 1
        args = _arguments(n.args)
        text = "lambda" + (" " + args if args else "") + ": " + _text(n.body)
    else:
        raise TypeError("unsupported AST node: " + k)
    return "(" + text + ")" if prec < minimum else text


def _pattern(n):
    k = _kind(n)
    if k == "MatchValue":
        return _text(n.value)
    if k == "MatchSingleton":
        return repr(n.value)
    if k == "MatchStar":
        return "*" + (n.name or "_")
    if k == "MatchSequence":
        return "[" + _join(n.patterns) + "]"
    if k == "MatchMapping":
        parts = [_pair(a, b) for a, b in zip(n.keys, n.patterns)]
        if n.rest:
            parts.append("**" + n.rest)
        return "{" + ", ".join(parts) + "}"
    if k == "MatchClass":
        parts = [_text(p) for p in n.patterns]
        for attr, value in zip(n.kwd_attrs, n.kwd_patterns):
            parts.append(attr + "=" + _text(value))
        return _text(n.cls) + "(" + ", ".join(parts) + ")"
    if k == "MatchAs":
        if n.pattern:
            return "(" + _text(n.pattern) + " as " + n.name + ")"
        return n.name or "_"
    if k == "MatchOr":
        return "(" + " | ".join(_text(p) for p in n.patterns) + ")"
    raise TypeError("unsupported pattern: " + k)


def _type_params(n):
    params = getattr(n, "type_params", None)
    return "[" + _join(params) + "]" if params else ""


def _simple(n):
    k = _kind(n)
    if k == "Expr":
        text = _text(n.value)
        # CPython writes a yield statement without parentheses.
        if _kind(n.value) in ("Yield", "YieldFrom"):
            text = text[1:-1]
        return text
    if k == "Assign":
        return " = ".join(_text(t) for t in n.targets) + " = " + _text(n.value)
    if k == "AugAssign":
        return _text(n.target) + " " + _BINARY[_kind(n.op)][0] + "= " + _text(n.value)
    if k == "AnnAssign":
        target = _text(n.target)
        if not n.simple and _kind(n.target) == "Name":
            target = "(" + target + ")"
        return target + ": " + _text(n.annotation) + (" = " + _text(n.value) if n.value else "")
    if k == "TypeAlias":
        return "type " + _text(n.name) + _type_params(n) + " = " + _text(n.value)
    if k == "Delete":
        return "del " + _join(n.targets)
    if k == "Assert":
        return "assert " + _text(n.test) + (", " + _text(n.msg) if n.msg else "")
    if k == "Raise":
        text = "raise " + _text(n.exc) if n.exc else "raise"
        return text + (" from " + _text(n.cause) if n.cause else "")
    if k == "Return":
        return "return " + _text(n.value) if n.value else "return"
    if k in ("Global", "Nonlocal"):
        return k.lower() + " " + ", ".join(n.names)
    if k in ("Pass", "Break", "Continue"):
        return k.lower()
    if k == "Import":
        return "import " + _join(n.names)
    if k == "ImportFrom":
        return "from " + "." * n.level + (n.module or "") + " import " + _join(n.names)
    if k == "Expression":
        return _text(n.body)
    if k == "FunctionType":
        return "(" + _join(n.argtypes) + ") -> " + _text(n.returns)
    return _text(n)


def _suite(lines, indent, header, body, ignores, comment=""):
    lines.append(indent + header + ":" + comment)
    for stmt in body:
        _statement(lines, indent + "    ", stmt, ignores)


def _statement(lines, indent, n, ignores, star=False):
    k = _kind(n)
    prefix = "async " if k.startswith("Async") else ""
    if k in ("FunctionDef", "AsyncFunctionDef", "ClassDef"):
        for deco in n.decorator_list:
            lines.append(indent + "@" + _text(deco))
        name = n.name + _type_params(n)
        if k == "ClassDef":
            bases = _join(n.bases + n.keywords)
            head = "class " + name + ("(" + bases + ")" if bases else "")
        else:
            head = prefix + "def " + name + "(" + _arguments(n.args) + ")"
            if n.returns:
                head += " -> " + _text(n.returns)
    elif k in ("If", "While"):
        head = k.lower() + " " + _text(n.test)
    elif k in ("For", "AsyncFor"):
        head = prefix + "for " + _text(n.target) + " in " + _text(n.iter)
    elif k in ("With", "AsyncWith"):
        items = _join(n.items)
        # A sole parenthesized expression can be read as the manager list.
        first = n.items[0]
        if (
            len(n.items) == 1
            and not first.optional_vars
            and _kind(first.context_expr) in ("Tuple", "GeneratorExp", "Yield", "YieldFrom")
        ):
            items = "(" + items + ")"
        head = prefix + "with " + items
    elif k in ("Try", "TryStar"):
        head = "try"
    elif k == "ExceptHandler":
        head = "except*" if star else "except"
        if n.type:
            head += " " + _text(n.type)
        if n.name:
            head += " as " + n.name
    elif k == "Match":
        _suite(lines, indent, "match " + _text(n.subject), n.cases, ignores)
        return
    elif k == "match_case":
        head = "case " + _text(n.pattern) + (" if " + _text(n.guard) if n.guard else "")
    else:
        lines.append(indent + _simple(n) + _type_comment(n, ignores))
        return
    _suite(lines, indent, head, n.body, ignores, _type_comment(n, ignores))
    for handler in getattr(n, "handlers", ()):
        _statement(lines, indent, handler, ignores, k == "TryStar")
    if getattr(n, "orelse", None):
        _suite(lines, indent, "else", n.orelse, ignores)
    if getattr(n, "finalbody", None):
        _suite(lines, indent, "finally", n.finalbody, ignores)


def unparse(node):
    """Return source for the current tree, including edits made since parsing."""
    lines = []
    ignores = {item.lineno: item.tag for item in getattr(node, "type_ignores", ())}
    if _kind(node) in ("Module", "Interactive"):
        node = node.body
    if isinstance(node, list):
        for stmt in node:
            _statement(lines, "", stmt, ignores)
    else:
        _statement(lines, "", node, ignores)
    return "\n".join(lines)
