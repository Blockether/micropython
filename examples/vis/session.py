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


def _stub(invoke, revision, tool_id, positional):
    async def call(*args, **payload):
        if len(args) > len(positional):
            raise TypeError("too many positional arguments")
        if args:
            for key, value in zip(positional, args):
                if key in payload:
                    raise TypeError("duplicate argument: " + key)
                payload[key] = value
        return await invoke(revision, tool_id, payload)

    return call


def bind(namespace, ctx, tools, revision, invoke):
    """Install the host's public names once, before running the first block."""
    if not tools:
        namespace.update(ctx=ctx, gather=gather)
        return
    bindings = _Namespace()
    bindings.ctx = ctx
    bindings.gather = gather
    for name, (tool_id, positional) in tools.items():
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
        setattr(scope, leaf, _stub(invoke, revision, tool_id, positional))
    namespace.update(bindings.__dict__)
