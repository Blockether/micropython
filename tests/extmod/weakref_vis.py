# requires: vis-profile

import gc

try:
    import weakref
except ImportError:
    print("SKIP")
    raise SystemExit


class Key:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        return 42

    def __eq__(self, other):
        return self.value == other.value


Mapping = weakref.WeakKeyDictionary[Key, str]
Streams = weakref.WeakSet[Key]
print(Mapping.__origin__ is weakref.WeakKeyDictionary, Mapping.__args__ == (Key, str))
print(Streams.__origin__ is weakref.WeakSet, Streams.__args__ == (Key,))
modules = weakref.WeakKeyDictionary[type(weakref), str]()
modules[weakref] = "loaded"
print(modules.get(weakref))
cache = Mapping()
streams = Streams()
key = Key(1)
cache[key] = "first"
cache[Key(1)] = "second"
streams.add(key)
streams.add(Key(1))
print(cache.get(key), cache.get(Key(2)), key in streams, len(streams))
print(tuple(streams)[0] is key, tuple(cache)[0] is key)


def insert():
    other = Key(2)
    cache[other] = "transient"
    streams.add(other)
    print(len(cache), len(streams), cache[other])


insert()
gc.collect()
print(len(cache), len(streams), cache[key])
streams.discard(key)
streams.discard(key)
del cache[key]
print(key in cache, key in streams)
try:
    cache[key]
except KeyError:
    print("missing")
