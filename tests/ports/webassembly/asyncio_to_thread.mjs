// No thread support: never run the callback on the JavaScript event loop.
const mp = await (await import(process.argv[2])).loadMicroPython();

await mp.runPythonAsync(`
import asyncio

try:
    await asyncio.to_thread(print, "must not run")
except NotImplementedError:
    print("unsupported")
`);
