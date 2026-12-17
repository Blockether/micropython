# requires: vis-profile
# Dict iteration follows insertion order, even after growth and deletion.
d = {"id": 1, "name": 2, "email": 3, "age": 4}
assert list(d.values()) == [1, 2, 3, 4]
assert list(dict(**d).items()) == list(d.items())
d.update({"name": 5, "phone": 6})
del d["email"]
d["email"] = 7
assert list(d.values()) == [1, 5, 4, 6, 7]
last = d.popitem()
assert last == ("email", 7)
assert list(d.keys()) == ["id", "name", "age", "phone"]


class Key:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        return 42

    def __eq__(self, other):
        return self.value == other.value


d.clear()
keys = [Key(i) for i in range(100)]
for k in keys:
    d[k] = k.value
for i in range(0, 100, 2):
    popped = d.pop(Key(i))
    assert popped == i
for i in range(100):
    d[Key(i)] = -i
order = list(range(1, 100, 2)) + list(range(0, 100, 2))
assert [k.value for k in d] == order
assert list(d)[0] is keys[1]
copy = d.copy()
for i in reversed(order):
    assert copy[Key(i)] == -i
    key, value = copy.popitem()
    assert key.value == i and value == -i
assert not copy and len(d) == 100

import sys

if sys.implementation.name == "micropython":
    # A comparison can invalidate the table during a lookup.
    class ClearingKey:
        def __hash__(self):
            return 42

        def __eq__(self, other):
            d.clear()
            return False


    d = {ClearingKey(): 1}
    d[Key(2)] = 2
    assert list(d.values()) == [2]
    assert d[Key(2)] == 2

    # A comparison can replace the chain head without changing the table size.
    class ReplacingKey:
        def __hash__(self):
            return 42

        def __eq__(self, other):
            if other is target and len(d) == 2:
                d.popitem()
                d[Key(3)] = 3
            return False


    target = Key(3)
    d = {ReplacingKey(): 1, Key(2): 2}
    d[target] = 4
    assert list(d.values()) == [1, 4]

    # OrderedDict uses linear lookup, even for copies and fromkeys.
    from collections import OrderedDict
    d = OrderedDict()
    d[[]] = 1
    assert d.copy()[[]] == 1
    assert OrderedDict.fromkeys([[]], 2)[[]] == 2
print("ok")
