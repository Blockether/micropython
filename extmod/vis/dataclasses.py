"""Dataclass records for MicroPython. Slots restrict writes, not object layout."""

from collections import OrderedDict
from types import MappingProxyType
from typing import ClassVar, _annotations, get_origin

MISSING = object()
_EMPTY_METADATA = MappingProxyType({})


class FrozenInstanceError(AttributeError):
    pass


class Field:
    def __init__(self, default, default_factory, init, repr, compare, metadata, kw_only):
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr
        self.compare = compare
        self.metadata = _EMPTY_METADATA if metadata is None else MappingProxyType(metadata)
        self.kw_only = kw_only


def field(
    *,
    default=MISSING,
    default_factory=MISSING,
    init=True,
    repr=True,
    compare=True,
    metadata=None,
    kw_only=MISSING,
):
    if default is not MISSING and default_factory is not MISSING:
        raise ValueError("cannot specify both default and default_factory")
    return Field(default, default_factory, init, repr, compare, metadata, kw_only)


def is_dataclass(obj):
    return hasattr(obj if isinstance(obj, type) else type(obj), "__dataclass_fields__")


def fields(obj):
    if not is_dataclass(obj):
        raise TypeError("expected a dataclass type or instance")
    return tuple(obj.__dataclass_fields__.values())


def replace(obj, **changes):
    if isinstance(obj, type) or not is_dataclass(obj):
        raise TypeError("expected a dataclass instance")
    for f in fields(obj):
        if f.init:
            if f.name not in changes:
                changes[f.name] = getattr(obj, f.name)
        elif f.name in changes:
            raise ValueError("cannot replace non-init field: " + f.name)
    return type(obj)(**changes)


def _collect(cls, kw_only):
    result = OrderedDict()
    for index in range(len(cls.__bases__) - 1, -1, -1):
        base = cls.__bases__[index]
        for f in getattr(base, "__dataclass_fields__", {}).values():
            result[f.name] = f
    for name, hint in _annotations(cls).items():
        if hint is ClassVar or get_origin(hint) is ClassVar:
            continue
        if isinstance(hint, str) and hint.split("[", 1)[0] in ("ClassVar", "typing.ClassVar"):
            continue
        value = cls.__dict__.get(name, MISSING)
        if isinstance(value, Field):
            f = value
            if f.default is MISSING:
                delattr(cls, name)
            else:
                setattr(cls, name, f.default)
        else:
            f = field(default=value)
        if isinstance(f.default, (list, dict, set)):
            raise ValueError("mutable default for field: " + name)
        if f.kw_only is MISSING:
            f.kw_only = kw_only
        f.name = name
        f.type = hint
        result[name] = f
    return result


def _repr(self):
    parts = ["%s=%r" % (f.name, getattr(self, f.name)) for f in fields(self) if f.repr]
    return type(self).__name__ + "(" + ", ".join(parts) + ")"


def _values(obj):
    return tuple(getattr(obj, f.name) for f in fields(obj) if f.compare)


def _eq(self, other):
    return type(self) is type(other) and _values(self) == _values(other)


def _hash(self):
    return hash(_values(self))


def _frozen(self, name, *args):
    raise FrozenInstanceError("cannot modify field: " + name)


def _set_slot(self, name, value):
    if name not in self.__dataclass_fields__:
        raise AttributeError(name)
    object.__setattr__(self, name, value)


def dataclass(cls=None, *, frozen=False, slots=False, kw_only=False):
    def decorate(cls):
        members = _collect(cls, kw_only)
        positional = []
        optional = False
        for f in members.values():
            if f.init and not f.kw_only:
                if f.default is not MISSING or f.default_factory is not MISSING:
                    optional = True
                elif optional:
                    raise TypeError("required argument after default: " + f.name)
                positional.append(f.name)

        def __init__(self, *args, **kwargs):
            if len(args) > len(positional):
                raise TypeError("too many positional arguments")
            for name, value in zip(positional, args):
                if name in kwargs:
                    raise TypeError("duplicate argument: " + name)
                kwargs[name] = value
            for name, f in members.items():
                if f.init and name in kwargs:
                    value = kwargs.pop(name)
                elif f.default_factory is not MISSING:
                    value = f.default_factory()
                elif f.default is not MISSING:
                    value = f.default
                elif not f.init:
                    continue
                else:
                    raise TypeError("missing argument: " + name)
                object.__setattr__(self, name, value)
            if kwargs:
                raise TypeError("unexpected argument: " + next(iter(kwargs)))
            if hasattr(self, "__post_init__"):
                self.__post_init__()

        cls.__dataclass_fields__ = members
        cls.__match_args__ = tuple(positional)
        if "__init__" not in cls.__dict__:
            cls.__init__ = __init__
        if "__repr__" not in cls.__dict__:
            cls.__repr__ = _repr
        if "__eq__" not in cls.__dict__:
            cls.__eq__ = _eq
        if "__hash__" not in cls.__dict__:
            cls.__hash__ = _hash if frozen else None
        if frozen:
            cls.__setattr__ = _frozen
            cls.__delattr__ = _frozen
        elif slots:
            cls.__setattr__ = _set_slot
        return cls

    return decorate if cls is None else decorate(cls)
