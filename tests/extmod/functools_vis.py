# requires: vis-profile

from functools import cached_property, lru_cache, partial, reduce


class Record:
    def __init__(self):
        self.calls = 0

    @cached_property
    def value(self):
        self.calls += 1
        return self.calls


a, b = Record(), Record()
assert a.value == a.value == b.value == 1
a.value = None
assert a.value is None
del a.value
assert a.value == 2 and b.calls == 1
assert reduce(partial(lambda x, y: x + y), [2, 3]) == 5
print("ok")
