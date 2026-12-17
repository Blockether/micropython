# requires: vis-profile
# A long-lived dict should not keep its peak allocation after a burst.
import gc
import sys


def burst():
    d = {}
    measure = sys.implementation.name == "micropython" and hasattr(gc, "mem_alloc")
    if measure:
        gc.collect()
        base = gc.mem_alloc()
    for i in range(1024):
        d[i] = i
    if measure:
        gc.collect()
        peak = gc.mem_alloc() - base
    for i in range(1023, 7, -1):
        del d[i]
    if measure:
        gc.collect()
        assert gc.mem_alloc() - base < peak // 4
    assert list(d) == list(range(8))
    for i in range(8, 1024):
        d[i] = i
    for i in range(1023, -1, -1):
        assert d.popitem() == (i, i)


class Key:
    def __init__(self, value):
        self.value = value
        self.calls = 0

    def __hash__(self):
        self.calls += 1
        return self.value % 5


def churn():
    keys = [Key(i) for i in range(128)]
    d = {k: k.value for k in keys}
    for i in range(1000):
        k = keys.pop(-2 if i % 2 else i % len(keys))
        d[k] = d.pop(k)
        keys.append(k)
    assert list(d) == keys
    for k in keys[5:]:
        del d[k]
    calls = sum(k.calls for k in keys)
    assert calls == 128 + 2000 + 123
    assert list(d.copy()) == keys[:5]
    assert all(d[k] == k.value for k in keys[:5])


def locked_delete():
    import micropython

    if not hasattr(micropython, "heap_lock"):
        return
    d = {i: i for i in range(128)}
    micropython.heap_lock()
    try:
        for i in range(124):
            del d[i]
    finally:
        micropython.heap_unlock()
    assert list(d) == [124, 125, 126, 127]
    assert d[126] == 126
    d[128] = 128
    assert d.popitem() == (128, 128)


if sys.implementation.name == "micropython":
    locked_delete()
churn()
burst()
print("ok")
