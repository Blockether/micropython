# requires: vis-profile
# Concurrent awaits share a gather result, including cancellation.
# requires: async

try:
    import asyncio
except ImportError:
    print("SKIP")
    raise SystemExit


async def child(gate, log):
    log.append("started")
    try:
        await gate.wait()
        return 42
    finally:
        await asyncio.sleep(0)
        log.append("finished")


async def observe(group, log):
    try:
        return await group
    except asyncio.CancelledError:
        assert log == ["started", "finished"]
        return None


async def shared(cancel):
    gate = asyncio.Event()
    log = []
    group = asyncio.gather(child(gate, log), return_exceptions=True)
    first = asyncio.create_task(observe(group, log))
    second = asyncio.create_task(observe(group, log))
    await asyncio.sleep(0)
    assert log == ["started"]
    if cancel:
        first.cancel()
    else:
        gate.set()
    for _ in range(10):
        await asyncio.sleep(0)
    assert first.done() and second.done()
    result = await first
    assert result == (None if cancel else [42])
    assert await second is result
    assert await observe(group, log) is result
    assert not group.cancel()


async def main():
    await shared(False)
    await shared(True)
    # A cancelled child fails the gather without cancelling or joining its sibling.
    gate = asyncio.Event()
    task = asyncio.create_task(gate.wait())
    sibling = asyncio.create_task(gate.wait())
    group = asyncio.gather(task, sibling)
    task.cancel()
    for _ in range(3):
        await asyncio.sleep(0)
    assert not group.cancel()
    try:
        await group
    except asyncio.CancelledError:
        assert not sibling.done()
    else:
        assert False
    gate.set()
    await sibling
    print("OK")


asyncio.run(main())
