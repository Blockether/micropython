# requires: vis-profile

from typing import get_args, get_origin
from collections.abc import Mapping

value = str | int | float | bool | None | list["Leaf"] | dict[str, "Leaf"]
assert get_args(value)[:5] == (str, int, float, bool, type(None))
assert get_origin(get_args(value)[5]) is list
assert get_args(get_args(value)[6]) == (str, "Leaf")
assert (int | int) is int
assert get_args(tuple[int, Mapping[str, int]])[0] is int
try:
    int[str]
except TypeError:
    pass
else:
    raise AssertionError
from types import MappingProxyType, UnionType

assert isinstance(str | int, UnionType)
assert not isinstance(list[str], UnionType)
data = {"a": 1}
proxy = MappingProxyType(data)
data["a"] = 2
assert proxy["a"] == 2 and proxy.copy() == data
try:
    proxy["b"] = None
except TypeError:
    pass
else:
    raise AssertionError
print("ok")
