"""Read package data through the same VFS as ordinary file reads."""

from importlib import import_module
from pathlib import Path


class _Resource:
    def __init__(self, path):
        self._path = path

    @property
    def name(self):
        return self._path.name

    def is_dir(self):
        return self._path.is_dir()

    def is_file(self):
        return self._path.is_file()

    def iterdir(self):
        for path in self._path.iterdir():
            yield _Resource(path)

    def joinpath(self, *parts):
        for part in parts:
            if Path._windows:
                if ":" in part:
                    raise ValueError("expected a relative resource path")
                part = part.replace("\\", "/")
            if part.startswith("/") or ".." in part.split("/") or "\x00" in part:
                raise ValueError("expected a relative resource path")
        return _Resource(self._path.joinpath(*parts))

    __truediv__ = joinpath

    def open(self, mode="r", encoding=None):
        if mode not in ("r", "rt", "rb"):
            raise ValueError("package resources are read-only")
        return self._path.open(mode, encoding=encoding)

    def read_bytes(self):
        return self._path.read_bytes()

    def read_text(self, encoding=None):
        return self._path.read_text(encoding=encoding)


def files(anchor):
    if isinstance(anchor, str):
        anchor = import_module(anchor)
    # MicroPython stores a single string in a filesystem package's __path__.
    path = getattr(anchor, "__path__", None)
    if not isinstance(path, str) or not path or path.startswith(".frozen/"):
        raise TypeError("expected a filesystem package")
    return _Resource(Path(path).absolute())
