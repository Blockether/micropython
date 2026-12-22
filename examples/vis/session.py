"""Experimental Vis bindings for a host-owned MicroPython namespace."""

import asyncio


async def gather(*calls):
    """Keep tool failures in their slots, but propagate task cancellation."""
    results = await asyncio.gather(*calls, return_exceptions=True)
    for result in results:
        if isinstance(result, asyncio.CancelledError):
            raise result
    return results


class _Namespace:
    pass


class _Tool:
    def __init__(self, invoke, revision, name, tool):
        self.invoke = invoke
        self.revision = revision
        self.tool = tool
        self.__name__ = name.split(".")[-1]
        self.__doc__ = tool.get("doc") or "Call " + name + "."

    @property
    def __signature__(self):
        from inspect import Parameter, Signature
        params = []
        for arg in self.tool["params"]:
            kind = getattr(Parameter, arg["kind"].upper())
            optional = not arg["required"] and kind not in (Parameter.VAR_POSITIONAL, Parameter.VAR_KEYWORD)
            params.append(Parameter(arg["name"], kind, default=None if optional else Parameter.empty))
        return Signature(params)

    @property
    def __source__(self):
        return "async def %s%s:\n    %r\n    ...\n" % (self.__name__, self.__signature__, self.__doc__)

    async def __call__(self, *args, **payload):
        positional = [p["name"] for p in self.tool["params"]
                      if p["kind"] in ("positional_only", "positional_or_keyword")]
        if len(args) > len(positional):
            raise TypeError("too many positional arguments")
        for key, value in zip(positional, args):
            if key in payload:
                raise TypeError("duplicate argument: " + key)
            payload[key] = value
        return await self.invoke(self.revision, self.tool["id"], payload)


def _observe(tool, token):
    def invoke(revision, name, args):
        return tool.invoke(revision, name, args, token)

    observed = _Tool(invoke, tool.revision, tool.__name__, tool.tool)

    def resolve(target):
        return observed if target is tool else target

    return resolve


def fold_sites(source, tool, proofs):
    """Only direct top-level calls can carry a site in the compiled block."""
    if tool is None or "fold_session" not in source:
        return None
    try:
        import ast
        data = source.encode()
        offsets = [0]
        for i, ch in enumerate(data):
            if ch == 10 or (ch == 13 and data[i + 1:i + 2] != b"\n"):
                offsets.append(i + 1)
        sites = {}
        tree = ast.parse(source)
        # The native lexer injects tokens for interpolation. Their columns
        # are not necessarily columns of the original source.
        if any(isinstance(n, ast.JoinedStr) for n in ast.walk(tree)):
            return None
        for stmt in tree.body:
            if not isinstance(stmt, ast.Expr):
                continue
            expr = stmt.value
            if (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name)
                    and expr.func.id == "print" and len(expr.args) == 1 and not expr.keywords):
                expr = expr.args[0]
            if not isinstance(expr, ast.Await) or not isinstance(expr.value, ast.Call):
                continue
            call = expr.value
            func = call.func
            if not (isinstance(func, ast.Attribute) and func.attr == "fold_session"
                    and isinstance(func.value, ast.Name) and func.value.id == "session"
                    and len(call.args) == 2 and not call.keywords):
                continue
            key, gist = call.args
            if not all(isinstance(x, ast.Constant) and type(x.value) is str for x in (key, gist)):
                continue
            start = offsets[gist.lineno - 1] + gist.col_offset
            end = offsets[gist.end_lineno - 1] + gist.end_col_offset
            text = data[start:end]
            if not gist.value or b"\\" in text or b"\r" in text:
                continue
            for quote in (b"'", b'"', b"'" * 3, b'"' * 3):
                if text == quote + gist.value.encode() + quote:
                    site = (key.value, gist.value, start + len(quote), end - len(quote))
                    break
            else:
                continue
            # The AST counts UTF-8 bytes. The native lexer also expands tabs.
            line = func.end_lineno
            position = func.end_col_offset - len(func.attr)
            column = 1
            for byte in data[offsets[line - 1]:offsets[line - 1] + position]:
                column += 8 - (column - 1) % 8 if byte == 9 else 1
            token = object()
            proofs[token] = site
            sites[line, column] = _observe(tool, token)
        return sites or None
    except (
        AttributeError, ImportError, LookupError, MemoryError, OverflowError,
        RuntimeError, SyntaxError, TypeError, ValueError,
    ):
        # A parser difference must not change which blocks the VM can run.
        proofs.clear()
        return None


def bind(namespace, ctx, tools, revision, invoke):
    """Install the host's public names once, before running the first block."""
    if not tools:
        namespace.update(ctx=ctx, gather=gather)
        return
    bindings = _Namespace()
    bindings.ctx = ctx
    bindings.gather = gather
    for name, tool in tools.items():
        parts = name.split(".")
        if parts[0] in namespace or parts[0] in ("ctx", "gather"):
            raise ValueError("binding collision: " + name)
        scope = bindings
        leaf = parts.pop()
        for part in parts:
            if not part or part.startswith("__"):
                raise ValueError("invalid binding: " + name)
            child = getattr(scope, part, None)
            if child is None:
                child = _Namespace()
                setattr(scope, part, child)
            if not isinstance(child, _Namespace):
                raise ValueError("binding collision: " + name)
            scope = child
        if not leaf or leaf.startswith("__"):
            raise ValueError("invalid binding: " + name)
        if hasattr(scope, leaf):
            raise ValueError("binding collision: " + name)
        setattr(scope, leaf, _Tool(invoke, revision, name, tool))
    namespace.update(bindings.__dict__)
