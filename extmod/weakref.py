"""Weak collections backed by the native GC's weak references."""

from uweakref import ref, finalize


class _Key:
    # Native refs compare by identity. Cache the referent's hash so the GC
    # callback can remove the entry even after the referent has gone away.
    def __init__(self, key, data=None):
        self._hash = hash(key)
        self.data = data
        self.ref = ref(key, self if data is not None else None)

    def __hash__(self):
        return self._hash

    def __eq__(self, other):
        if self is other:
            return True
        a = self.ref()
        b = other.ref()
        return a is not None and b is not None and (a is b or a == b)

    def __call__(self, dead):
        self.data.pop(self, None)


class WeakKeyDictionary:
    def __init__(self, mapping=None):
        self._data = {}
        if mapping is not None:
            self.update(mapping)

    def __len__(self):
        return len(self._data)

    def __contains__(self, key):
        try:
            return _Key(key) in self._data
        except TypeError:
            return False

    def __getitem__(self, key):
        return self._data[_Key(key)]

    def __setitem__(self, key, value):
        self._data[_Key(key, self._data)] = value

    def __delitem__(self, key):
        del self._data[_Key(key)]

    def get(self, key, default=None):
        return self._data.get(_Key(key), default)

    def pop(self, key, *default):
        return self._data.pop(_Key(key), *default)

    def clear(self):
        self._data.clear()

    def update(self, mapping):
        for key, value in mapping.items():
            self[key] = value

    def __iter__(self):
        # Snapshot references, not keys: callbacks can run between yields.
        for entry in tuple(self._data):
            key = entry.ref()
            if key is not None:
                yield key

    keys = __iter__

    def items(self):
        for key in self:
            yield key, self[key]

    def values(self):
        for key in self:
            yield self[key]


class WeakSet:
    def __init__(self, data=()):
        self._keys = WeakKeyDictionary()
        self.update(data)

    def __len__(self):
        return len(self._keys)

    def __iter__(self):
        return iter(self._keys)

    def __contains__(self, key):
        return key in self._keys

    def add(self, key):
        self._keys[key] = None

    def discard(self, key):
        self._keys.pop(key, None)

    def remove(self, key):
        del self._keys[key]

    def clear(self):
        self._keys.clear()

    def update(self, data):
        for key in data:
            self.add(key)


# MicroPython lacks type.__getitem__. Keep parameterized constructors callable
# and expose their metadata to typing.get_origin and typing.get_args.
class _Alias:
    def __init__(self, origin, args):
        self.__origin__ = origin
        self.__args__ = args

    def __call__(self, *args, **kwargs):
        return self.__origin__(*args, **kwargs)


class _Constructor:
    def __init__(self, cls):
        self._cls = cls
        self.__name__ = cls.__name__

    def __getitem__(self, args):
        return _Alias(self, args if isinstance(args, tuple) else (args,))

    def __call__(self, *args, **kwargs):
        return self._cls(*args, **kwargs)

    def __instancecheck__(self, obj):
        return isinstance(obj, self._cls)

    def __subclasscheck__(self, cls):
        return issubclass(cls, self._cls)


WeakKeyDictionary = _Constructor(WeakKeyDictionary)
WeakSet = _Constructor(WeakSet)
