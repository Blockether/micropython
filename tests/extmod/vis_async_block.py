# requires: vis-profile
# Vis compiles blocks with top-level await enabled, unlike a normal script.
import sys

if sys.implementation.name == "micropython":
    try:
        import _vis_block
    except ImportError:
        print("SKIP")
        raise SystemExit

    def block(source):
        return _vis_block.compile(source, globals())()
else:
    import ast

    def block(source):
        return eval(compile(source, "<block>", "exec", ast.PyCF_ALLOW_TOP_LEVEL_AWAIT))


class Stream:
    async def __aenter__(self):
        self.n = 0
        return self

    async def __aexit__(self, *exc):
        print("closed")

    def __aiter__(self):
        self.n = 0
        return self

    async def __anext__(self):
        if self.n == 2:
            raise StopAsyncIteration
        self.n += 1
        return self.n


async def twice(x):
    return x * 2


for source in (
    "async with Stream() as s: print(s.n)",
    "async for i in Stream(): print(i)",
    "print([await twice(i) for i in range(3)])",
    "print([[await twice(i) for i in range(j)] for j in range(3)])",
    "async def f(): return [i for i in range(3) if await twice(i)]\nprint(await f())",
    "def f():\n    async for i in Stream(): pass",
):
    try:
        result = block(source)
    except SyntaxError:
        print("syntax error")
        continue
    if result is not None:
        try:
            result.send(None)
        except StopIteration:
            pass
