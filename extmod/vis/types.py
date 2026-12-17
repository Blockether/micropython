from _types import *
from typing import _UnionAlias as UnionType


class MappingProxyType:
    """A read-only view that reflects changes to the underlying mapping."""

    def __init__(self, mapping):
        if not hasattr(mapping, "keys"):
            raise TypeError("expected a mapping")
        self._mapping = mapping

    def __getitem__(self, key):
        return self._mapping[key]

    def __iter__(self):
        return iter(self._mapping)

    def __len__(self):
        return len(self._mapping)

    def __contains__(self, key):
        return key in self._mapping

    def __eq__(self, other):
        return self._mapping == other

    def keys(self):
        return self._mapping.keys()

    def items(self):
        return self._mapping.items()

    def values(self):
        return self._mapping.values()

    def get(self, key, default=None):
        return self._mapping.get(key, default)

    def copy(self):
        return self._mapping.copy()
