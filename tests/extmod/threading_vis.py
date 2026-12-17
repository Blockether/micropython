# requires: vis-profile
# The Vis runtime needs real workers, not synchronous calls to the target.
import sys
import threading

main = threading.get_ident()
assert threading.current_thread().ident == main
lock = threading.Lock()
with lock:
    assert lock.locked() and not lock.acquire(False)
    assert not lock.acquire(timeout=0)
assert not lock.locked()
try:
    lock.release()
except RuntimeError:
    pass
else:
    assert False

recursive = threading.RLock()
with recursive:
    with recursive:
        pass

state = threading.local()
state.value = 1
ready = threading.Event()
go = threading.Event()
results = []


def worker(a, b):
    assert threading.current_thread() is thread
    assert threading.get_ident() != main
    assert not hasattr(state, "value")
    state.value = a + b
    assert not recursive.acquire(False)
    try:
        recursive.release()
    except RuntimeError:
        pass
    else:
        assert False
    ready.set()
    assert go.wait(3)
    with recursive:
        results.append(state.value)


thread = threading.Thread(target=worker, args=(2,), kwargs={"b": 3}, name="worker", daemon=True)
assert not thread.is_alive()
if sys.platform == "webassembly":
    for action in (thread.start, ready.wait):
        try:
            action()
        except NotImplementedError:
            pass
        else:
            assert False
    assert not thread.is_alive() and not results
else:
    with recursive:
        thread.start()
        assert ready.wait(3)
        thread.join(0.01)
        assert thread.is_alive() and thread in threading.enumerate()
        go.set()
    thread.join(3)
    assert not thread.is_alive() and results == [5] and state.value == 1
    try:
        thread.start()
    except RuntimeError:
        pass
    else:
        assert False

    changed = threading.Condition()
    notified = []

    def signal():
        with changed:
            notified.append(True)
            changed.notify_all()

    with changed:
        with changed:
            timer = threading.Timer(0.01, signal)
            timer.start()
            assert changed.wait_for(lambda: notified, 3)
    timer.join(3)
    assert timer.finished.is_set()
    assert not timer.is_alive()
    ready.clear()
    assert not ready.wait(0.01)
print("ok")
