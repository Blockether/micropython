# requires: vis-profile
# Small interned-key dicts need only the key/value array.
import sys


def check_space():
    import gc

    if not hasattr(gc, "mem_alloc"):
        return
    ds = [None] * 64
    gc.collect()
    start = gc.mem_alloc()
    for i in range(len(ds)):
        ds[i] = {}
    gc.collect()
    empty = gc.mem_alloc()
    for d in ds:
        d["a"] = d["b"] = d["c"] = d["d"] = 1
        d["e"] = d["f"] = d["g"] = d["h"] = 2
    gc.collect()
    # Eight pairs take four times the space of a four-word dict header.
    assert gc.mem_alloc() - empty <= 5 * (empty - start)
    assert len(ds[-1]) == 8


if sys.implementation.name == "micropython":
    check_space()

for d in ({}, {"a": 1}, dict.fromkeys("abcdefghijk")):
    try:
        d.get([])
    except TypeError:
        pass
    else:
        raise AssertionError


d = {"a": 1, "b": 2, "c": 3}
del d["b"]
d["b"] = 4
copy = d.copy()
copy[42] = 5
assert list(copy.copy().items()) == [("a", 1), ("c", 3), ("b", 4), (42, 5)]
assert copy.popitem() == (42, 5)
assert d.popitem() == ("b", 4)
for key in ("b", "d", "e", "f", "g", "h", "i", "j", "k"):
    d[key] = key
assert list(d) == list("acbdefghijk")
assert all(d[k] == k for k in "bdefghijk")

# Cached identity must not skip the hash method on a later lookup.
class Key:
    calls = 0

    def __hash__(self):
        self.calls += 1
        return 42


key = Key()
d = {key: 1}
assert d[key] == 1 and key.calls == 2
print("ok")
