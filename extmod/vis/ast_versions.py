"""Best-effort grammar checks for ast.parse(feature_version=...)."""

import ast as a


_FEATURES = {
    a.MatMult: (5, "The '@' operator is"),
    a.AsyncFunctionDef: (5, "Async functions are"),
    a.AnnAssign: (6, "Variable annotation syntax is"),
    a.NamedExpr: (8, "Assignment expressions are"),
    a.Match: (10, "Pattern matching is"),
    a.TryStar: (11, "Exception groups are"),
    a.TypeAlias: (12, "Type statement is"),
}


def _require(version, minimum, feature):
    if version < minimum:
        raise SyntaxError(feature + " only supported in Python 3.%d and greater" % minimum)


def _minor(version):
    if isinstance(version, tuple):
        major, version = version
        if major != 3:
            raise ValueError("Unsupported major version")
    if not isinstance(version, int) and hasattr(type(version), "__index__"):
        version = version.__index__()
    if not isinstance(version, int):
        raise TypeError("feature_version must be an integer or (3, minor)")
    if not -(1 << 31) <= version < (1 << 31):
        raise OverflowError("Python int too large to convert to C int")
    if not 4 <= version <= 12:
        raise ValueError("supported feature versions are Python 3.4 through 3.12")
    return version


def legacy(version):
    return _minor(version) < 7


def _field_keywords(token):
    from ast_expressions import _FString, _quote
    from ast_tokens import tokenize

    text = token[0]
    q = _quote(text)
    if q <= 0 or "f" not in text[:q].lower():
        return
    field = _FString(text, False, token, 0)
    data = field.data
    i = 0
    while True:
        i = data.find(b"{", i)
        if i < 0:
            return
        if data[i + 1] == 123:
            i += 2
            continue
        row, start = field.location(i)
        end = field.separator(i + 1)
        tokens = tokenize(b"(" + data[i + 1 : end] + b"\n)")
        # Legacy async lookahead consumes a field-closing brace or colon
        # in 3.12. The last three tokens are the wrapper ')', newline and EOF.
        if tokens[-4][0] == "async" and data[end] in b"}:":
            raise SyntaxError("invalid f-string field after async")
        for word, line, col in _soft_keywords(tokens):
            yield word, row + line - 1, col + start if line == 1 else col
        i = end


def _soft_keywords(tokens):
    # Before 3.7 only 'async def' and its suite reserve async and await.
    depth = 0
    scope = None
    for i, (word, line, col, _, _) in enumerate(tokens):
        if word == "<indent>":
            depth += 1
        elif word == "<dedent>":
            depth -= 1
            if scope == depth:
                scope = None
        elif scope is not None:
            if word == "\n" and depth == scope and tokens[i + 1][0] != "<indent>":
                scope = None
        elif word == "async" and tokens[i + 1][0] == "def":
            scope = depth
        elif word in ("async", "await"):
            yield word, line, col
        elif "async" in word or "await" in word:
            yield from _field_keywords(tokens[i])


def _restore_debug(node, lines, original):
    # Debug fields copy the expression into the preceding literal. Replace
    # only that suffix: the decoded literal may itself contain a placeholder.
    previous = None
    for part in node.values:
        if isinstance(part, a.FormattedValue) and isinstance(previous, a.Constant):
            if (previous.end_lineno, previous.end_col_offset) > (part.lineno, part.col_offset):
                rows = lines[part.lineno - 1 : previous.end_lineno]
                rows[-1] = rows[-1][: previous.end_col_offset]
                rows[0] = rows[0][part.col_offset + 1 :]
                suffix = "\n".join(row.decode().split("#", 1)[0] for row in rows)
                if suffix and previous.value.endswith(suffix):
                    text = suffix
                    for name, word in original.items():
                        text = text.replace(name, word)
                    previous.value = previous.value[: -len(suffix)] + text
        previous = part


def parse_legacy(source, mode, version, type_comments):
    from ast_tokens import tokenize

    # Substitute only identifier tokens. Equal byte widths keep locations and
    # type comments intact, including after non-ASCII names.
    names = {}
    tokens = tokenize(source)
    lines = None
    for word, line, col in _soft_keywords(tokens):
        if lines is None:
            raw = source.encode()
            used = {raw[i : i + 5] for i, c in enumerate(raw) if c == 95}
            lines = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
        if word not in names:
            for i in range(65536):
                name = "_%04x" % i
                if name.encode() not in used:
                    used.add(name.encode())
                    names[word] = name
                    break
            else:
                raise SyntaxError("too many identifiers")
        if not isinstance(lines[line - 1], bytearray):
            lines[line - 1] = bytearray(lines[line - 1])
        lines[line - 1][col : col + 5] = names[word].encode()
    if lines is not None:
        source = b"\n".join(lines).decode()
    tree = a.parse(source, mode=mode, type_comments=type_comments)
    validate(tree, source, version)
    if names:
        original = {name: word for word, name in names.items()}
        for node in a.walk(tree):
            if isinstance(node, a.JoinedStr):
                _restore_debug(node, lines, original)
            if isinstance(node, (a.Constant, a.TypeIgnore)):
                continue
            for field, value in a.iter_fields(node):
                if isinstance(value, str) and field != "type_comment":
                    if value in original:
                        setattr(node, field, original[value])
                    elif "." in value:
                        parts = [original.get(part, part) for part in value.split(".")]
                        setattr(node, field, ".".join(parts))
                elif field == "names" and isinstance(node, (a.Global, a.Nonlocal)):
                    node.names = [original.get(item, item) for item in value]
    return tree


def validate(tree, source, version):
    version = _minor(version)
    if version == 12:
        return

    # The tree keeps the numeric value but not the spelling of the literal.
    lines = None
    if version < 6 and "_" in source:
        lines = source.encode().replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")

    pending = [(tree, False)]
    while pending:
        node, in_async = pending.pop()
        if getattr(node, "type_params", None):
            _require(version, 12, "Type parameter lists are")
        feature = _FEATURES.get(type(node))
        if feature:
            _require(version, *feature)
        elif isinstance(node, a.arguments) and node.posonlyargs:
            _require(version, 8, "Positional-only parameters are")
        elif isinstance(node, a.comprehension) and node.is_async:
            _require(version, 6 if in_async else 7, "Async comprehensions are")
        elif isinstance(node, (a.AsyncFor, a.AsyncWith, a.Await)):
            # Before 3.7 async and await were soft keywords inside async def.
            _require(version, 5 if in_async else 7, "Async statements and await are")
        elif (
            lines
            and isinstance(node, a.Constant)
            and isinstance(node.value, (int, float, complex))
        ):
            literal = lines[node.lineno - 1][node.col_offset : node.end_col_offset]
            if b"_" in literal:
                _require(version, 6, "Underscores in numeric literals are")
        in_async = in_async or isinstance(node, a.AsyncFunctionDef)
        for child in a.iter_child_nodes(node):
            pending.append((child, in_async))
