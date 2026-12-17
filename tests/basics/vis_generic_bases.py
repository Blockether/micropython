# requires: vis-profile

from typing import Any


alias = dict[str, Any]


class Record(alias):
    pass


record = Record(x=3)
print(isinstance(record, dict), record["x"])
print(Record.__bases__ == (dict,), Record.__orig_bases__[0] is alias)


class Mixin:
    pass


class Rows(Mixin, list[int]):
    pass


print(Rows.__bases__ == (Mixin, list), Rows.__orig_bases__ == (Mixin, list[int]))


class _Alias:
    __origin__ = dict

    def __init__(self):
        pass


try:
    class Bad(_Alias()):
        pass
except TypeError:
    print("not an alias")
