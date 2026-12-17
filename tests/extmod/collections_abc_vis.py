# requires: vis-profile

from collections.abc import Callable, Mapping, MutableMapping, Sequence, Iterable, Iterator
from typing import get_args, get_origin

assert isinstance({}, (str, Mapping)) and isinstance({}, MutableMapping)
assert isinstance([1], Sequence) and isinstance("", Sequence)
assert not isinstance({}, Sequence) and not isinstance([], Mapping)
assert not isinstance({}, Callable) and isinstance(len, Callable)
assert isinstance(iter([]), Iterator) and isinstance([], Iterable)
assert not isinstance([], Iterator)
assert issubclass(tuple, Sequence) and issubclass(dict, Mapping)
assert get_origin(Mapping[str, int]) is Mapping
assert get_args(Sequence[bytes]) == (bytes,)
print("ok")
