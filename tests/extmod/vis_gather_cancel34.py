# requires: vis-profile
# Cancelling a waiter must cancel its children before their next step.
# requires: async

try:
    import asyncio
except ImportError:
    print("SKIP")
    raise SystemExit


async def child(log):
    log.append("started")
    try:
        await asyncio.sleep(0)
        log.append("ran")
    finally:
        await asyncio.sleep(0)
        log.append("finished")


async def wait(log):
    await asyncio.gather(child(log), child(log), return_exceptions=True)


async def main():
    task = asyncio.create_task(child([]))
    task.cancel()
    result = await asyncio.gather(task, return_exceptions=True)
    assert isinstance(result[0], asyncio.CancelledError)
    assert result[0].args == ("",)

    for steps in (1, 2):
        log = []
        waiter = asyncio.create_task(wait(log))
        for _ in range(steps):
            await asyncio.sleep(0)
        assert waiter.cancel()
        try:
            await waiter
        except asyncio.CancelledError:
            assert log == ([] if steps == 1 else ["started", "started", "finished", "finished"])
        else:
            assert False
    print("OK")


asyncio.run(main())
