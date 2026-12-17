"""Read installed wheel metadata and entry points from filesystem packages."""

import os
import sys
from importlib import import_module


class PackageNotFoundError(ImportError):
    pass


class EntryPoint:
    def __init__(self, name, value, group):
        self.name = name
        self.value = value
        self.group = group
        path = value.split("[", 1)[0].strip().split(":", 1)
        self.module = path[0].strip()
        self.attr = path[1].strip() if len(path) == 2 else None

    def load(self):
        value = import_module(self.module)
        if self.attr:
            for name in self.attr.split("."):
                value = getattr(value, name)
        return value


class Distribution:
    def __init__(self, path):
        self._path = path

    def read_text(self, name):
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            raise ValueError("expected a metadata file name")
        try:
            with open(self._path + "/" + name) as f:
                return f.read()
        except OSError as exc:
            if exc.errno != 2:
                raise

    @property
    def version(self):
        for line in (self.read_text("METADATA") or "").splitlines():
            if not line:
                break
            if line.lower().startswith("version:"):
                return line[8:].strip()
        raise ValueError("missing distribution version")

    @property
    def requires(self):
        items = []
        requirement = False
        for line in (self.read_text("METADATA") or "").splitlines():
            if not line:
                break
            if line[0] in " \t":
                if requirement:
                    items[-1] += "\n" + line
                continue
            requirement = line.lower().startswith("requires-dist:")
            if requirement:
                items.append(line[14:].strip())
        return items or None

    @property
    def entry_points(self):
        items = []
        group = None
        for line in (self.read_text("entry_points.txt") or "").splitlines():
            line = line.strip()
            if not line or line[0] in "#;":
                continue
            if line.startswith("[") and line.endswith("]"):
                group = line[1:-1].strip()
            elif group and "=" in line:
                name, value = line.split("=", 1)
                items.append(EntryPoint(name.strip(), value.strip(), group))
            else:
                raise ValueError("invalid entry point")
        return tuple(items)


def _key(name):
    return name.lower().replace("-", "_").replace(".", "_")


def _installed():
    seen = set()
    for path in sys.path:
        if path == ".frozen":
            continue
        path = path or "."
        try:
            names = os.listdir(path)
        except OSError as exc:
            if exc.errno not in (2, 20):
                raise
            continue
        for name in sorted(names):
            if name.endswith(".dist-info"):
                key = _key(name.split("-", 1)[0])
                if key not in seen:
                    seen.add(key)
                    yield key, Distribution(path + "/" + name)


def distribution(name):
    for key, dist in _installed():
        if key == _key(name):
            return dist
    raise PackageNotFoundError(name)


def version(name):
    return distribution(name).version


def requires(name):
    return distribution(name).requires


def entry_points(*, group=None, name=None):
    return tuple(
        ep
        for _, dist in _installed()
        for ep in dist.entry_points
        if (group is None or group == ep.group) and (name is None or name == ep.name)
    )
