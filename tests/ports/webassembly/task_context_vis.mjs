// requires: vis-profile
// A context can hold a reference back to its task, defeating weak keys.
const mp = await (await import(process.argv[2])).loadMicroPython();
await mp.runPythonAsync(`
import asyncio, contextvars, gc
slot = contextvars.ContextVar('slot')
async def child():
    slot.set((asyncio.current_task(), bytearray(16384)))
    await asyncio.sleep(0)
async def run():
    for i in range(32):
        task = asyncio.create_task(child())
        await task
        assert task not in contextvars._contexts()
    gc.collect()
await run()
print("ok")
`);
