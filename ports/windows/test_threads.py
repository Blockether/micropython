"""Run on the Windows Vis peer. The subprocess harness bounds native deadlocks."""

import _thread
import _vis_block
import asyncio
import gc
import sys
import threading
import time


def wait_idle():
    start = time.ticks_ms()
    while _vis_block.threads_active():
        assert time.ticks_diff(time.ticks_ms(), start) < 2000
        time.sleep_ms(1)


def check_gc():
    gate = _thread.allocate_lock()
    ready = [threading.Event() for _ in range(3)]
    results = [None] * len(ready)

    def worker(i):
        # Only the blocked worker holds this buffer across collections.
        data = bytearray([i + 1] * 512)
        ready[i].set()
        with gate:
            gc.collect()
            results[i] = (_thread.get_ident(), sum(data))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(len(ready))]
    with gate:
        for thread in threads:
            thread.start()
            assert _vis_block.threads_active()
        for event in ready:
            assert event.wait(2)
        ids = {_thread.get_ident()}
        for thread in threads:
            assert thread.is_alive()
            ids.add(thread.ident)
        assert len(ids) == len(threads) + 1
        for _ in range(8):
            gc.collect()
            bytearray(512)
    for i, thread in enumerate(threads):
        thread.join(2)
        assert not thread.is_alive()
        assert results[i] == (thread.ident, 512 * (i + 1))
    wait_idle()


def main():
    if sys.platform == "win32":
        assert sys.implementation._thread == "GIL"
    main_thread = threading.main_thread()
    assert threading.current_thread() is main_thread
    assert main_thread.ident == _thread.get_ident()
    assert not _vis_block.threads_active()

    exits = []

    def exit_worker():
        exits.append(_thread.get_ident())
        _thread.exit()
        exits.append(None)

    for i in range(4):
        check_gc()
        ident = _thread.start_new_thread(exit_worker, ())
        wait_idle()
        assert len(exits) == i + 1 and exits[i] == ident != main_thread.ident
        gc.collect()
    assert asyncio.run(asyncio.to_thread(_thread.get_ident)) != main_thread.ident
    wait_idle()
    assert threading.enumerate() == [main_thread]
    print("native threads ok")


if __name__ == "__main__":
    main()
