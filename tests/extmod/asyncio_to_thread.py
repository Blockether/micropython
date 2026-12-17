# requires: vis-profile
# Test asyncio.to_thread on native and threadless ports.
try:
    import asyncio
except ImportError:
    print("SKIP")
    raise SystemExit

try:
    import _thread
except ImportError:
    _thread = None


def worker(value, *, scale):
    return _thread.get_ident(), value * scale


def fail(exc):
    raise exc


async def main():
    if _thread is None:
        try:
            await asyncio.to_thread(print, "must not run")
        except TypeError:
            # WebAssembly can transfer Python bytecode but not builtins.
            import sys

            assert sys.platform == "webassembly"
            print("OK")
        except NotImplementedError:
            print("OK")
        return

    ident, result = await asyncio.to_thread(worker, 6, scale=7)
    assert ident != _thread.get_ident()
    assert result == 42
    exc = ValueError("worker")
    assert await asyncio.to_thread(lambda: exc) is exc
    try:
        await asyncio.to_thread(fail, exc)
    except ValueError as caught:
        assert caught is exc
        print("OK")


asyncio.run(main())
