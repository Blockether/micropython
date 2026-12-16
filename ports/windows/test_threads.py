"""Run on the Windows Vis peer. Thread imports must not imply native workers."""

import asyncio
import sys
import threading


def main():
    assert not hasattr(sys.implementation, "_thread")
    try:
        import _thread
    except ImportError:
        pass
    else:
        raise AssertionError("Windows Vis now needs the native peer thread tests")

    calls = []

    def worker():
        calls.append(1)

    try:
        threading.Thread(target=worker).start()
    except NotImplementedError as exc:
        assert "_thread" in str(exc)
    else:
        raise AssertionError("Thread.start did not report missing _thread")

    try:
        asyncio.run(asyncio.to_thread(worker))
    except NotImplementedError as exc:
        assert "_thread" in str(exc)
    else:
        raise AssertionError("asyncio.to_thread did not report missing _thread")

    assert not calls
    print("native threads unavailable")


if __name__ == "__main__":
    main()
