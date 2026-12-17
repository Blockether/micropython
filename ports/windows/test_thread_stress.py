"""Run with CPython 3.11 and the packaged Windows MicroPython executable."""

import sys


BATCHES = (20, 250, 250, 250, 250)


def stress():
    import _thread
    import _vis_block
    import gc
    from test_threads import wait_idle

    gate = _thread.allocate_lock()
    results = []

    def worker(data, early_exit):
        with gate:
            gc.collect()
            results.append((_thread.get_ident(), sum(data)))
        if early_exit:
            _thread.exit()
            results.append(None)

    if sys.platform == "win32":
        assert sys.implementation._thread == "GIL"
    for count in BATCHES:
        for i in range(count):
            value = i + 1
            with gate:
                # Only the pending worker roots its argument across this collection.
                ident = _thread.start_new_thread(worker, (bytearray([value] * 512), i % 2))
                gc.collect()
                assert _vis_block.threads_active()
            gc.collect()
            wait_idle()
            gc.collect()
            assert results == [(ident, value * 512)], (i, results)
            results.clear()
        # Pause with no active workers while the parent counts our handles.
        print(count)
        assert sys.stdin.read(1) == "."


def monitor(exe):
    import ctypes
    import subprocess
    import threading
    from ctypes import wintypes

    get_count = ctypes.WinDLL("kernel32", use_last_error=True).GetProcessHandleCount
    get_count.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    get_count.restype = wintypes.BOOL
    with subprocess.Popen(
        [exe, __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as child:
        timer = threading.Timer(120, child.kill)
        timer.start()
        try:
            samples = []
            for count in BATCHES:
                line = child.stdout.readline()
                assert line == f"{count}\n", (line, samples)
                handles = wintypes.DWORD()
                if not get_count(int(child._handle), ctypes.byref(handles)):
                    raise ctypes.WinError(ctypes.get_last_error())
                samples.append(handles.value)
                child.stdin.write(".")
                child.stdin.flush()
            assert child.wait() == 0
        finally:
            timer.cancel()
            if child.poll() is None:
                child.kill()
        print("Windows handles after warmup and each batch:", samples)
        assert max(samples) == samples[0], samples


if __name__ == "__main__":
    if sys.implementation.name == "micropython":
        stress()
    else:
        monitor(sys.argv[1])
