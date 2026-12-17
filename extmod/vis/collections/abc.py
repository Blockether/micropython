"""Runtime collection checks and type aliases for the Vis ports."""

from typing import _Alias


class _Collection:
    def __init__(self, name, concrete=(), methods=()):
        self.__name__ = name
        self.concrete = concrete
        self.methods = methods

    def __getitem__(self, args):
        return _Alias(self, args if isinstance(args, tuple) else (args,))

    def __subclasscheck__(self, cls):
        if issubclass(cls, self.concrete):
            return True
        return bool(self.methods) and all(getattr(cls, m, None) is not None for m in self.methods)

    def __instancecheck__(self, obj):
        if self is Callable:
            return callable(obj)
        if self is Iterator or self is Iterable:
            try:
                it = iter(obj)
            except TypeError:
                return False
            return self is Iterable or it is obj
        return self.__subclasscheck__(type(obj))


_seq = (tuple, list, range, str, bytes, bytearray, memoryview)
_mapping = ("__getitem__", "keys", "items", "values", "get")
Mapping = _Collection("Mapping", (dict,), _mapping)
MutableMapping = _Collection("MutableMapping", (dict,), _mapping + ("__setitem__", "__delitem__"))
Sequence = _Collection("Sequence", _seq)
MutableSequence = _Collection("MutableSequence", (list, bytearray))
Set = _Collection("Set", (set, frozenset))
Callable = _Collection("Callable", (type(len), type(lambda: None)), ("__call__",))
Iterable = _Collection("Iterable", _seq + (dict, set, frozenset), ("__iter__",))
Iterator = _Collection("Iterator", (type(iter([])),), ("__iter__", "__next__"))
AsyncIterable = _Collection("AsyncIterable", (), ("__aiter__",))
AsyncIterator = _Collection("AsyncIterator", (), ("__aiter__", "__anext__"))
Generator = _Collection("Generator", (type(x for x in ()),), ("send", "throw", "close"))
AsyncGenerator = _Collection("AsyncGenerator", (), ("asend", "athrow", "aclose"))
Awaitable = _Collection("Awaitable", (), ("__await__",))
Coroutine = _Collection("Coroutine", (), ("__await__", "send", "throw", "close"))
