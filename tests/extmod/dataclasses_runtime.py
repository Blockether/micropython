# requires: vis-profile

from dataclasses import MISSING, FrozenInstanceError, dataclass, field
from dataclasses import fields, is_dataclass, replace
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class Record:
    kind: ClassVar[str] = "data"
    name: str
    data: dict = field(default_factory=dict, repr=False, compare=False)
    tag: str = field(kw_only=True)

    def __post_init__(self):
        object.__setattr__(self, "name", self.name.upper())


@dataclass(frozen=True, slots=True, kw_only=True)
class Child(Record):
    count: int = 0


one = Child("abc", tag="x")
two = Child("abc", tag="x")
one.data[1] = 2
assert one == two and hash(one) == hash(two) and not two.data
assert repr(one) == "Child(name='ABC', tag='x', count=0)"
assert is_dataclass(one) and is_dataclass(Child) and not is_dataclass(object)
assert [f.name for f in fields(one)] == ["name", "data", "tag", "count"]
assert fields(Child)[1].default is MISSING and fields(one)[1].default_factory is dict
assert replace(one, count=3) == Child("abc", tag="x", count=3)
for make in (
    lambda: Record("a"),
    lambda: Record("a", {}, "x"),
    lambda: Record("a", name="b", tag="x"),
    lambda: replace(one, bad=True),
):
    try:
        make()
    except TypeError:
        pass
    else:
        raise AssertionError
try:
    one.name = "x"
except FrozenInstanceError:
    pass
else:
    raise AssertionError


@dataclass(slots=True)
class Mutable:
    data: list = field(default_factory=list)


item = Mutable()
item.data.append(1)
assert item.data == [1] and Mutable().data == []
try:
    item.extra = 1
except AttributeError:
    pass
else:
    raise AssertionError
print("ok")
