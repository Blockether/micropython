"""Vis filesystem path protocol and the MicroPython os package."""

from uos import *
from collections import namedtuple

try:
    from . import path
except ImportError:
    pass


def _path_method(cls):
    method = getattr(cls, "__fspath__", None)
    if method is not None:
        return method
    # micropython-lib Path imports os and only implements __str__.
    from pathlib import Path

    if issubclass(cls, Path):
        return Path.__str__


class _PathLike:
    __name__ = "PathLike"

    def __getitem__(self, arg):
        from typing import _Alias

        return _Alias(self, (arg,))

    def __subclasscheck__(self, cls):
        return _path_method(cls) is not None

    def __instancecheck__(self, obj):
        return self.__subclasscheck__(type(obj))


PathLike = _PathLike()


def fspath(path):
    if isinstance(path, (str, bytes)):
        return path
    method = _path_method(type(path))
    if method is None:
        raise TypeError("expected str, bytes or os.PathLike")
    value = method(path)
    if not isinstance(value, (str, bytes)):
        raise TypeError("__fspath__ must return str or bytes")
    return value


# Preserve micropython-lib's named stat fields.
stat_result = namedtuple(
    "stat_result",
    (
        "st_mode",
        "st_ino",
        "st_dev",
        "st_nlink",
        "st_uid",
        "st_gid",
        "st_size",
        "st_atime",
        "st_mtime",
        "st_ctime",
    ),
)

_listdir = listdir


def listdir(path="."):
    return _listdir(fspath(path))


_stat = stat


def stat(path):
    return stat_result(*_stat(fspath(path)))


try:
    from _environ import copy as _copy_environ
except ImportError:
    pass
else:

    def _env_string(value):
        if not isinstance(value, str):
            raise TypeError("expected str")
        if "\0" in value:
            raise ValueError("embedded null byte")
        return value

    class _Environ:
        # Read through libc so putenv and unsetenv cannot leave a stale cache.
        def get(self, key, default=None):
            if "=" in _env_string(key):
                return default
            return getenv(key, default)

        def __contains__(self, key):
            return self.get(key) is not None

        def __getitem__(self, key):
            value = self.get(key)
            if value is None:
                raise KeyError(key)
            return value

        def __setitem__(self, key, value):
            if "=" in _env_string(key):
                raise ValueError("illegal environment variable name")
            putenv(key, _env_string(value))

        def __delitem__(self, key):
            if key not in self:
                raise KeyError(key)
            unsetenv(key)

        def copy(self):
            return _copy_environ()

        def __iter__(self):
            return iter(self.copy())

        def __len__(self):
            return len(self.copy())

        def keys(self):
            return self.copy().keys()

        def items(self):
            return self.copy().items()

        def values(self):
            return self.copy().values()

        def setdefault(self, key, default=None):
            if key not in self:
                self[key] = default
            return self[key]

        def pop(self, key, *args):
            if len(args) > 1:
                raise TypeError("too many arguments")
            if args and key not in self:
                return args[0]
            value = self[key]
            del self[key]
            return value

        def update(self, other=(), **kwargs):
            for key, value in dict(other, **kwargs).items():
                self[key] = value

        def clear(self):
            for key in self:
                del self[key]

    environ = _Environ()
