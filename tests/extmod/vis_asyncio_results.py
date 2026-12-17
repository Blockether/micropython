# requires: async float vis-profile
try:
    import asyncio
except ImportError:
    print("SKIP")
    raise SystemExit


def worker(first, second, *, nested):
    assert first is second and first is nested[0]
    assert first is not nested[1]
    first.append(42)
    return first, nested


async def aliases():
    shared = []
    first, nested = await asyncio.to_thread(worker, shared, shared, nested=(shared, []))
    assert first is nested[0] and nested == ([42], [])
    values = ("word" * 40, 1 << 64, b"data", 1.5, (1,), {2: []})
    pairs = [(value, value) for value in values]
    result = await asyncio.to_thread(lambda data: data, pairs)
    for first, second in result:
        assert first is second


async def main():
    marker = []
    assert await asyncio.sleep(0, marker) is marker
    assert await asyncio.sleep(delay=0, result=False) is False
    assert await asyncio.gather(asyncio.sleep(0), asyncio.sleep(0, result=42)) == [None, 42]
    await aliases()
    print("OK")


if hasattr(asyncio, "run"):
    asyncio.run(main())
