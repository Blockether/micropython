# requires: vis-profile

from dataclasses import FrozenInstanceError, dataclass
from functools import cached_property

calls = []


@dataclass(frozen=True)
class Record:
    x: int

    @cached_property
    def n(self):
        calls.append(self.x)
        return self.x + 1

    def __str__(self):
        return str(self.n)


record = Record(3)
assert record.n == 4 and str(record) == "4"
assert calls == [3]
try:
    record.n = 5
except FrozenInstanceError:
    pass
else:
    raise AssertionError("cached property must stay frozen")
assert record.n == 4
print("ok")
