# requires: vis-profile

import asyncio
from contextlib import aclosing


class Resource:
    closed = False

    async def aclose(self):
        await asyncio.sleep(0)
        self.closed = True


async def test():
    obj = Resource()
    try:
        async with aclosing(obj) as resource:
            assert resource is obj and not resource.closed
            raise ValueError
    except ValueError:
        assert resource.closed
    else:
        raise AssertionError


asyncio.run(test())
print("ok")
