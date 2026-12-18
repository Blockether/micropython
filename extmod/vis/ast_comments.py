"""Attach type comments to a parsed AST using UTF-8 token positions."""

import ast as a
from ast_tokens import tokenize

_FUNCTION = (a.FunctionDef, a.AsyncFunctionDef)
_HEADER = _FUNCTION + (a.For, a.AsyncFor, a.With, a.AsyncWith)


def _parameters(args, tokens, starts, sites):
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults
    params = positional + args.kwonlyargs + [args.vararg, args.kwarg]
    for arg, default in zip(params, defaults + args.kw_defaults + [None, None]):
        if arg is None:
            continue
        # A comment follows the comma, or the final parameter before ')'.
        # Skip nested commas, including those in a lambda's parameter list.
        i = starts[arg.lineno, arg.col_offset]
        end = default or arg
        depth = 0
        while True:
            text, line, col, _, _ = tokens[i]
            if (
                not depth
                and text in (",", ")")
                and (line, col) >= (end.end_lineno, end.end_col_offset)
            ):
                sites[i if text == "," else i - 1] = arg
                break
            if text in ("(", "[", "{"):
                depth += 1
            elif text in (")", "]", "}"):
                depth -= 1
            i += 1


def _compound(node):
    return hasattr(node, "body") or isinstance(node, a.Match)


def _sites(tree, tokens):
    starts = {t[1:3]: i for i, t in enumerate(tokens)}
    sites = {}
    suites = {}
    for node in a.walk(tree):
        if isinstance(node, (a.stmt, a.ExceptHandler)) and _compound(node):
            end = node.end_lineno, node.end_col_offset
            suites.setdefault(end, []).append(node)
        if isinstance(node, a.Assign):
            i = starts[node.lineno, node.col_offset]
            while tokens[i][3:5] < (node.end_lineno, node.end_col_offset):
                i += 1
            sites[i] = node
        elif isinstance(node, _HEADER):
            i = starts[node.lineno, node.col_offset]
            while tokens[i][0] != "\n":
                i += 1
            if tokens[i - 1][0] == ":":
                sites[i - 1] = node
                if isinstance(node, _FUNCTION):
                    # A function also accepts a comment before its first indent.
                    sites[i] = node
            if isinstance(node, _FUNCTION):
                _parameters(node.args, tokens, starts, sites)
    return sites, suites, starts


def _with_comment(node, tokens, names, classes, start):
    # Only the ungrouped grammar accepts TYPE_COMMENT. In that grammar
    # (a, b) is a tuple expression and (a as b) is invalid.
    start += 2 if isinstance(node, a.AsyncWith) else 1
    if tokens[start][0] == "(":
        from ast_parser import Parser

        parser = Parser(tokens, names, classes[:])
        parser.pos = start
        items = [parser.r_with_item()]
        while parser.tok(",") is not None:
            items.append(parser.r_with_item())
        if None in items or parser.tok(":") is None:
            parser.fail()
        node.items = items


def _ignore(value):
    if not value.startswith("ignore"):
        return False
    if len(value) == 6:
        return True
    c = value[6]
    return ord(c) < 128 and not ("a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9")


def _field_comments(tree, lines):
    # The tokenizer emits one token per f-string. Inspect only multiline
    # replacement expressions, not literal text or format specifiers.
    from ast_expressions import _FString

    comments = {}
    for node in a.walk(tree):
        if not isinstance(node, a.FormattedValue) or node.lineno == node.end_lineno:
            continue
        raw = b"\n".join(lines[node.lineno - 1 : node.end_lineno])[node.col_offset :]
        if b"type:" not in raw:
            continue
        field = _FString(raw.decode(), False, (None, node.lineno, node.col_offset), 0)
        end = field.separator(1)
        # Parentheses suppress logical newlines just as in the field parser.
        tokens = tokenize(b"(" + raw[1:end] + b"\n)")
        i = 0
        for row, text in enumerate(raw[:end].split(b"\n"), 1):
            while tokens[i][1] <= row:
                i += 1
            prev = tokens[i - 1]
            if prev[3] > row:
                continue
            inline = prev[3] == row
            pos = text.find(b"#", prev[4] if inline else 0)
            if pos >= 0:
                comments[node.lineno + row - 1] = (
                    pos + (node.col_offset if row == 1 else 0),
                    inline,
                )
    return comments


def apply(tree, source):
    if "type:" not in source:
        return tree
    from ast_parser import Parser

    names = {}
    every = []
    tokens = []
    classes = []
    # The with-item parser needs the token classes too.
    for t, k in zip(tokenize(source, names, every, Parser.named), every):
        if t[0] not in ("<indent>", "<dedent>", ""):
            tokens.append(t)
            classes.append(k)
    sites = None
    i = 0
    lines = source.encode().replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
    fields = None
    simple = isinstance(tree, a.Interactive) and not _compound(tree.body[0])
    for line, raw in enumerate(lines, 1):
        # Only the gap after the last real token can hold a comment. A
        # multiline string consumes all the intervening physical lines.
        while i < len(tokens) and tokens[i][1] <= line:
            if tokens[i][0] == "\n" and tokens[i][1] == line:
                break
            i += 1
        prev = tokens[i - 1] if i else None
        if simple and prev and prev[0] == "\n":
            break
        if b"type:" not in raw:
            continue
        if prev and prev[3] > line:
            if fields is None:
                fields = _field_comments(tree, lines)
            if line not in fields:
                continue
            pos, inline = fields[line]
        else:
            inline = prev and prev[3] == line
            pos = raw.find(b"#", prev[4] if inline else 0)
        if not inline and line > 1 and lines[line - 2].endswith(b"\\"):
            previous = lines[line - 2]
            start = prev[4] if prev and prev[3] == line - 1 and prev[0] != "\n" else 0
            inline = previous.find(b"#", start) < 0
        if pos < 0:
            continue
        comment = raw[pos + 1 :].lstrip(b" \t")
        if not comment.startswith(b"type:"):
            continue
        # Only exec supplies a final newline after a bare type marker.
        if comment == b"type:" and line == len(lines) and not isinstance(tree, a.Module):
            continue
        value = comment[5:].lstrip(b" \t").decode()
        if _ignore(value):
            if isinstance(tree, a.Module):
                # CPython includes the newline for a comment-only line.
                tree.type_ignores.append(a.TypeIgnore(line, value[6:] + ("" if inline else "\n")))
            continue
        if fields and line in fields:
            raise SyntaxError("invalid type comment in f-string")
        if sites is None:
            sites, suites, starts = _sites(tree, tokens)
        node = sites.get(i - 1)
        if node is None or node.type_comment is not None:
            raise SyntaxError("invalid or duplicate type comment")
        node.type_comment = value
        if isinstance(node, a.Assign):
            # A final assignment also ends every enclosing suite.
            for parent in suites.get((node.end_lineno, node.end_col_offset), ()):
                parent.end_lineno, parent.end_col_offset = line, len(raw)
            node.end_lineno, node.end_col_offset = line, len(raw)
        elif isinstance(node, (a.With, a.AsyncWith)):
            _with_comment(node, tokens, names, classes, starts[node.lineno, node.col_offset])
    return tree
