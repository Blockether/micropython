# requires: vis-profile
# FIFO deletes must leave the same order in every view of the remaining entries.
def check(n, start):
    d = {i: -i for i in range(n)}
    for i in range(start):
        assert d.pop(i) == -i
        assert i not in d
    expected = list(range(start, n))
    assert list(d) == expected
    copy = d.copy()
    for i in reversed(expected):
        assert copy.popitem() == (i, -i)
    assert not copy
    copy[0] = 1
    assert copy[0] == 1
    for i in range(n, 2 * n):
        d[i] = -i
    for i in range(start, 2 * n):
        assert d.pop(i) == -i
    assert not d


for n in (8, 47, 128, 512):
    for start in (1, n // 2, n - 1, n):
        check(n, start)

# Mix front and middle removals with reinsertion and keyword unpacking.
keys = ["k%d" % i for i in range(128)]
d = {k: i for i, k in enumerate(keys)}
for i in range(256):
    k = keys.pop((0, 3, -2)[i % 3])
    d[k] = d.pop(k)
    keys.append(k)
    assert next(iter(d)) == keys[0]
    assert list(dict(**d)) == keys

print("ok")
