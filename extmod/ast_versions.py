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


def validate(tree, source, version):
    if isinstance(version, tuple):
        major, version = version
        if major != 3:
            raise ValueError("Unsupported major version")
    if not isinstance(version, int):
        raise TypeError("feature_version must be an integer or (3, minor)")
    if not 4 <= version <= 12:
        raise ValueError("supported feature versions are Python 3.4 through 3.12")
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
        elif lines and isinstance(node, a.Constant) and isinstance(node.value, (int, float, complex)):
            literal = lines[node.lineno - 1][node.col_offset : node.end_col_offset]
            if b"_" in literal:
                _require(version, 6, "Underscores in numeric literals are")
        in_async = in_async or isinstance(node, a.AsyncFunctionDef)
        for child in a.iter_child_nodes(node):
            pending.append((child, in_async))
