# requires: vis-profile

import asyncio
from contextvars import ContextVar, copy_context

v = ContextVar("demo", default="unset")
token = v.set("root")
ctx = copy_context()
ctx.run(v.set, "other")
assert v.get() == "root" and ctx[v] == "other"
try:
    ctx.run(v.reset, token)
except ValueError:
    pass
else:
    raise AssertionError


async def child(value):
    assert v.get() == "root"
    v.set(value)
    await asyncio.sleep(0)
    return v.get()


async def main():
    assert await asyncio.gather(child(1), child(2)) == [1, 2]
    assert v.get() == "root"


asyncio.run(main())
v.reset(token)
assert v.get() == "unset"
try:
    v.reset(token)
except RuntimeError:
    pass
else:
    raise AssertionError
print("ok")
