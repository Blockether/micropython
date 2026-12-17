# requires: vis-profile

from pathlib import Path
from os import PathLike, fspath, stat
from typing import get_args, get_origin


class File:
    def __init__(self, value):
        self.value = value

    def __fspath__(self):
        return self.value


class Child(File):
    pass


assert get_origin(PathLike[str]) is PathLike
assert get_args(PathLike[bytes]) == (bytes,)
for cls in (Path, File, Child):
    assert issubclass(cls, PathLike)
    assert isinstance(cls("name"), (str, PathLike))
    assert fspath(cls("name")) == "name"
assert fspath(Path("dir") / "file") == "dir/file"
assert stat(Path(".")).st_mode == stat(".")[0]
for value in ("file", b"file"):
    assert not isinstance(value, PathLike)
    assert fspath(value) is value
    assert fspath(Child(value)) is value


bad = File("name")
bad.__fspath__ = lambda: "shadow"
assert fspath(bad) == "name"
for value in (None, 42, bytearray(b"name"), File(None), File(Path("name"))):
    try:
        fspath(value)
    except TypeError:
        continue
    raise AssertionError(value)
from os import listdir

assert sorted(listdir(Path("."))) == sorted(listdir("."))
print("ok")
