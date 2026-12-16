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
