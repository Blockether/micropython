# requires: vis-profile
# gather schedules its children immediately and joins their cancellation cleanup.
# requires: async

try:
    import asyncio
except ImportError:
    print("SKIP")
    raise SystemExit


async def child(log):
    log.append("started")
    try:
        await asyncio.sleep(10)
    finally:
        await asyncio.sleep(0)
        log.append("finished")


async def group(log, collect):
    await asyncio.gather(child(log), child(log), return_exceptions=collect)


async def mark(log):
    log.append("ran")
    return 42


async def main():
    g = asyncio.gather(asyncio.sleep(0, result=42))
    print(await g, await g, g.cancel())
    log = []
    pending = asyncio.gather(mark(log))
    await asyncio.sleep(0)
    print(log)
    print(await pending)

    log = []
    pending = asyncio.gather(child(log), return_exceptions=True)
    await asyncio.sleep(0)
    print(pending.cancel())
    try:
        await pending
    except asyncio.CancelledError:
        print(log)

    for collect in (False, True):
        log = []
        task = asyncio.create_task(group(log, collect))
        while len(log) < 2:
            await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            print(log)


asyncio.run(main())
