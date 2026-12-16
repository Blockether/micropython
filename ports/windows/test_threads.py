"""Run on the Windows Vis peer. Thread imports must not imply native workers."""

import _vis_block
import asyncio
import sys
import threading


def requires_worker(call):
    try:
        call()
    except NotImplementedError as exc:
        assert "_thread" in str(exc)
    else:
        raise AssertionError("expected missing _thread")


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

    main_thread = threading.main_thread()
    assert threading.current_thread() is main_thread
    assert main_thread.ident == threading.get_ident()
    for thread in (threading.Thread(target=worker), threading.Timer(0, worker)):
        requires_worker(thread.start)
        assert thread.ident is None and not thread.is_alive()
    requires_worker(lambda: asyncio.run(asyncio.to_thread(worker)))
    assert not calls
    assert threading.enumerate() == [main_thread]
    assert not _vis_block.threads_active()

    event = threading.Event()
    assert not event.wait(0)
    requires_worker(event.wait)
    event.set()
    assert event.wait()

    lock = threading.Lock()
    with lock:
        assert not lock.acquire(False)
        requires_worker(lock.acquire)
    assert not lock.locked()
    print("native threads unavailable")


if __name__ == "__main__":
    main()
