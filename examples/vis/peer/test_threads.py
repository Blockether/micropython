# Run with the Vis session binary. The peer must see even unstarted workers
# and workers whose asyncio waiter has been cancelled.
import _thread
import _vis_block
import asyncio
import threading
import time


def wait_idle():
    start = time.ticks_ms()
    while _vis_block.threads_active():
        assert time.ticks_diff(time.ticks_ms(), start) < 2000
        time.sleep_ms(1)


gate = threading.Event()
assert not _vis_block.threads_active()
_thread.start_new_thread(gate.wait, ())
assert _vis_block.threads_active()
gate.set()
wait_idle()

gate.clear()
worker = threading.Thread(target=gate.wait, daemon=True)
worker.start()
assert _vis_block.threads_active()
gate.set()
worker.join()
wait_idle()


async def cancelled():
    gate.clear()
    task = asyncio.create_task(asyncio.to_thread(gate.wait))
    await asyncio.sleep_ms(1)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError
    assert _vis_block.threads_active()
    gate.set()


asyncio.run(cancelled())
wait_idle()


def check_wire_owner():
    import _vis

    for func, args in ((_vis.watch, (-1, None, None)), (_vis.ready, (0,))):
        try:
            func(*args)
        except OSError:
            continue
        return False
    return True


assert asyncio.run(asyncio.to_thread(check_wire_owner))
wait_idle()
print("ok")
