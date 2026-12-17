"""Paths for the Vis SDK on MicroPython VFS."""

import errno
import os
import sys


class PurePosixPath:
    _windows = False

    def __init__(self, *segments):
        parts = []
        for segment in segments:
            segment = os.fspath(segment)
            if not isinstance(segment, str):
                raise TypeError("expected a text path")
            if self._windows:
                segment = segment.replace("\\", "/")
                if segment[1:3] == ":/" and segment[0].isalpha():
                    parts = [segment[:3]]
                    segment = segment[3:].lstrip("/")
                elif segment.startswith("//"):
                    share = segment[2:].split("/", 2)
                    if len(share) >= 2 and share[0] and share[1]:
                        parts = ["//" + share[0] + "/" + share[1] + "/"]
                        segment = share[2].lstrip("/") if len(share) == 3 else ""
            if segment.startswith("/"):
                parts = ["/"]
            for part in segment.split("/"):
                if part and part != ".":
                    parts.append(part)
        self.parts = tuple(parts)

    def __str__(self):
        if self.is_absolute():
            return self.parts[0] + "/".join(self.parts[1:])
        return "/".join(self.parts) or "."

    __fspath__ = __str__
    as_posix = __str__

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, str(self))

    def __eq__(self, other):
        return isinstance(other, PurePosixPath) and self.parts == other.parts

    def __hash__(self):
        return hash(self.parts)

    def __lt__(self, other):
        return self.parts < other.parts

    def joinpath(self, *others):
        return type(self)(self, *others)

    __truediv__ = joinpath

    def __rtruediv__(self, other):
        return type(self)(other, self)

    def is_absolute(self):
        return bool(self.parts) and self.parts[0].endswith("/")

    def is_relative_to(self, other):
        other = type(self)(other)
        return (
            self.is_absolute() == other.is_absolute()
            and self.parts[: len(other.parts)] == other.parts
        )

    def relative_to(self, other):
        other = type(self)(other)
        if not self.is_relative_to(other):
            raise ValueError("path is not relative to base")
        return type(self)(*self.parts[len(other.parts) :])

    @property
    def name(self):
        return self.parts[-1] if self.parts and not self.parts[-1].endswith("/") else ""

    @property
    def parent(self):
        return type(self)(*self.parts[:-1]) if self.name else self

    @property
    def parents(self):
        result = []
        path = self
        while path.name:
            path = path.parent
            result.append(path)
        return tuple(result)

    @property
    def suffix(self):
        name = self.name
        dot = name.rfind(".")
        return name[dot:] if 0 < dot < len(name) - 1 else ""

    @property
    def stem(self):
        return self.name[: -len(self.suffix) or None]

    def with_name(self, name):
        if self._windows and "\\" in name:
            raise ValueError("invalid path name")
        if not self.name or not name or name == "." or "/" in name:
            raise ValueError("invalid path name")
        return self.parent / name

    def with_suffix(self, suffix):
        if suffix and (not suffix.startswith(".") or suffix == "."):
            raise ValueError("invalid suffix")
        return self.with_name(self.stem + suffix)


PurePath = PurePosixPath


class Path(PurePosixPath):
    _windows = sys.platform == "win32"

    @classmethod
    def cwd(cls):
        return cls(os.getcwd())

    @classmethod
    def home(cls):
        return cls("~").expanduser()

    def expanduser(self):
        if self.parts and self.parts[0].startswith("~"):
            home = os.getenv("HOME") if hasattr(os, "getenv") else None
            if not home or self.parts[0] != "~":
                raise RuntimeError("could not determine home directory")
            return type(self)(home, *self.parts[1:])
        return self

    def absolute(self):
        return self if self.is_absolute() else self.cwd() / self

    def resolve(self, strict=False):
        # VFS lacks readlink. Do not promise strict symlink resolution.
        if strict:
            raise NotImplementedError("strict resolution requires readlink")
        parts = self.absolute().parts
        result = type(self)(parts[0])
        for part in parts[1:]:
            result = result.parent if part == ".." else result / part
        return result

    def stat(self):
        return os.stat(str(self))

    def _mode(self):
        try:
            return self.stat()[0] & 0xF000
        except OSError as exc:
            if exc.errno != errno.ENOENT:
                raise
            return 0

    def exists(self):
        return bool(self._mode())

    def is_file(self):
        return self._mode() == 0x8000

    def is_dir(self):
        return self._mode() == 0x4000

    def iterdir(self):
        for entry in os.ilistdir(str(self)):
            yield self / entry[0]

    def _glob(self, pattern, recursive):
        if pattern.count("*") != 1 or "?" in pattern or "/" in pattern:
            raise NotImplementedError("expected a single * wildcard")
        prefix, suffix = pattern.split("*")
        for name, mode, *_ in os.ilistdir(str(self)):
            child = self / name
            if name.startswith(prefix) and name.endswith(suffix):
                yield child
            if recursive and mode == 0x4000:
                yield from child._glob(pattern, True)

    def glob(self, pattern):
        return self._glob(pattern, False)

    def rglob(self, pattern):
        return self._glob(pattern, True)

    def mkdir(self, parents=False, exist_ok=False):
        try:
            os.mkdir(str(self))
        except OSError as exc:
            if parents and exc.errno == errno.ENOENT and self.name:
                self.parent.mkdir(parents=True, exist_ok=True)
                self.mkdir(exist_ok=exist_ok)
            elif not (exist_ok and exc.errno == errno.EEXIST and self.is_dir()):
                raise

    def rmdir(self):
        os.rmdir(str(self))

    def unlink(self, missing_ok=False):
        try:
            os.remove(str(self))
        except OSError as exc:
            if not missing_ok or exc.errno != errno.ENOENT:
                raise

    def rename(self, target):
        target = type(self)(target)
        os.rename(str(self), str(target))
        return target

    replace = rename

    def touch(self, exist_ok=True):
        if not exist_ok and self.exists():
            raise OSError(errno.EEXIST)
        with self.open("a"):
            pass

    def open(self, mode="r", encoding=None):
        return open(str(self), mode, encoding=encoding)

    def read_text(self, encoding=None):
        with self.open(encoding=encoding) as stream:
            return stream.read()

    def read_bytes(self):
        with self.open("rb") as stream:
            return stream.read()

    def write_text(self, data, encoding=None):
        with self.open("w", encoding=encoding) as stream:
            return stream.write(data)

    def write_bytes(self, data):
        with self.open("wb") as stream:
            return stream.write(data)
