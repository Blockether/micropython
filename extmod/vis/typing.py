"""Runtime typing helpers. Only get_type_hints evaluates forward references."""

from collections import OrderedDict, namedtuple
import sys

TYPE_CHECKING = False


def cast(typ, val):
    return val


def assert_type(val, typ):
    return val


def assert_never(arg):
    raise AssertionError("Expected code to be unreachable, but got: %r" % (arg,))


class _Alias:
    def __init__(self, origin, args):
        self.__origin__ = origin
        self.__args__ = args

    def __eq__(self, other):
        return (
            isinstance(other, _Alias)
            and self.__origin__ is other.__origin__
            and self.__args__ == other.__args__
        )

    def __hash__(self):
        return hash((self.__origin__, self.__args__))

    def __or__(self, other):
        return Union[self, other]


class _UnionAlias(_Alias):
    pass


def _generic(origin, args):
    return _Alias(origin, args if isinstance(args, tuple) else (args,))


def _union(left, right):
    if right is not None and not isinstance(right, (type, _Alias, _Form, TypeVar)):
        raise TypeError("expected a type")
    return Union[left, right]


class _Form:
    def __init__(self, name):
        self.__name__ = name

    def __repr__(self):
        return "typing." + self.__name__

    def __getitem__(self, args):
        if self is Optional:
            return Union[args, type(None)]
        if not isinstance(args, tuple):
            args = (args,)
        if self is Union:
            items = []
            for arg in args:
                for item in get_args(arg) if get_origin(arg) is Union else (arg,):
                    if item is None:
                        item = type(None)
                    if item not in items:
                        items.append(item)
            if len(items) == 1:
                return items[0]
            return _UnionAlias(self, tuple(items))
        return _Alias(self, args)

    def __or__(self, other):
        return Union[self, other]


Annotated = _Form("Annotated")
Any = _Form("Any")
ClassVar = _Form("ClassVar")
Concatenate = _Form("Concatenate")
Final = _Form("Final")
IO = _Form("IO")
Literal = _Form("Literal")
Never = _Form("Never")
NotRequired = _Form("NotRequired")
Optional = _Form("Optional")
Self = _Form("Self")
TypeAlias = _Form("TypeAlias")
TypeGuard = _Form("TypeGuard")
Union = _Form("Union")
Unpack = _Form("Unpack")


def get_origin(tp):
    return getattr(tp, "__origin__", None)


def get_args(tp):
    return getattr(tp, "__args__", ())


class TypeVar:
    def __init__(self, name, *constraints, bound=None, covariant=False, contravariant=False):
        if len(constraints) == 1 or (constraints and bound is not None):
            raise TypeError("invalid TypeVar constraints")
        if covariant and contravariant:
            raise ValueError("conflicting variance")
        self.__name__ = name
        self.__constraints__ = constraints
        self.__bound__ = bound
        self.__covariant__ = covariant
        self.__contravariant__ = contravariant

    def __or__(self, other):
        return Union[self, other]


class ParamSpec(TypeVar):
    @property
    def args(self):
        return _Alias(self, ())

    @property
    def kwargs(self):
        return _Alias(self, ())


class TypeVarTuple:
    def __init__(self, name):
        self.__name__ = name

    def __iter__(self):
        return iter((Unpack[self],))


class _Generic:
    def __getitem__(self, params):
        if not isinstance(params, tuple):
            params = (params,)
        if not params or not all(isinstance(p, (TypeVar, TypeVarTuple)) for p in params):
            raise TypeError("expected type variables")
        return type("Generic", (), {"__parameters__": params})


Generic = _Generic()


class Protocol:
    _is_protocol = True
    _is_runtime_protocol = False


def runtime_checkable(cls):
    # The VM only supports nominal isinstance checks.
    if not issubclass(cls, Protocol):
        raise TypeError("expected protocol class")
    cls._is_runtime_protocol = True
    return cls


@runtime_checkable
class SupportsInt(Protocol):
    def __int__(self):
        raise NotImplementedError


@runtime_checkable
class SupportsIndex(Protocol):
    def __index__(self):
        raise NotImplementedError


class TypedDict(dict):
    __total__ = True

    def __init_subclass__(cls, *, total=True):
        cls.__total__ = total

    def __new__(cls, *args, **kwargs):
        return dict(*args, **kwargs)


def _module(cls):
    if cls.__module__ == "__main__":
        import __main__

        return __main__
    return sys.modules[cls.__module__]


def _read_hint(src, text):
    # Defaults and comments start outside strings. Parenthesised hints may span lines.
    parts = []
    depth = 0
    quote = None
    escaped = False
    while True:
        for i, ch in enumerate(text):
            if quote:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif ch == "#" or (ch == "=" and depth == 0):
                text = text[:i]
                break
        parts.append(text.strip())
        if depth <= 0:
            return " ".join(parts)
        text = next(src)


def _source_annotations(cls):
    # MicroPython discards annotation bytecode. Recover simple class declarations
    # in source modules, in declaration order. Never evaluate them here.
    path = getattr(_module(cls), "__file__", "")
    if not path.endswith(".py"):
        raise TypeError("class requires source or explicit __annotations__")
    result = OrderedDict()
    prefix = "class " + cls.__name__
    with open(path) as src:
        for line in src:
            if line.startswith(prefix + ":") or line.startswith(prefix + "("):
                break
        else:
            raise TypeError("cannot find class declaration: " + cls.__name__)
        indent = None
        doc = None
        for line in src:
            text = line.strip()
            if doc:
                if doc in text:
                    doc = None
                continue
            if not text or text.startswith("#"):
                continue
            depth = len(line) - len(line.lstrip())
            if not depth:
                break
            if indent is None:
                indent = depth
            if depth != indent:
                continue
            if text[:3] in ('"""', "'''"):
                if text[:3] not in text[3:]:
                    doc = text[:3]
                continue
            if ":" not in text:
                continue
            name, hint = text.split(":", 1)
            allowed = "_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
            if not name or any(ch not in allowed for ch in name):
                continue
            hint = _read_hint(src, hint)
            if hint:
                result[name] = hint
    return result


def _annotations(cls):
    if "__annotations__" not in cls.__dict__:
        cls.__annotations__ = _source_annotations(cls)
    return cls.__annotations__


def get_type_hints(obj, globalns=None, localns=None, *, include_extras=False):
    hints = {}
    if isinstance(obj, type):
        for base in obj.__bases__:
            if base is not object and hasattr(base, "__annotations__"):
                hints.update(
                    get_type_hints(base, globalns, localns, include_extras=include_extras)
                )
        annotations = _annotations(obj)
    else:
        annotations = getattr(obj, "__annotations__", {})
    for key, hint in annotations.items():
        if isinstance(hint, str):
            if globalns is None:
                globalns = _module(obj).__dict__
            hint = eval(hint, globalns, globalns if localns is None else localns)
        if not include_extras and get_origin(hint) in (Annotated, NotRequired):
            hint = get_args(hint)[0]
        hints[key] = type(None) if hint is None else hint
    return hints


class NamedTuple:
    def __new__(cls, *args, **kwargs):
        if "_record" not in cls.__dict__:
            cls._record = namedtuple(cls.__name__, tuple(_annotations(cls)))
        values = list(args)
        for key in tuple(cls.__annotations__)[len(args) :]:
            if key in kwargs:
                values.append(kwargs.pop(key))
            elif key in cls.__dict__:
                values.append(getattr(cls, key))
            else:
                raise TypeError("missing argument: " + key)
        if kwargs:
            raise TypeError("unexpected or duplicate argument")
        return cls._record(*values)


_overloads = {}


def _key(func):
    return (func.__globals__["__name__"], getattr(func, "__qualname__", func.__name__))


def _overload_dummy(*args, **kwargs):
    raise NotImplementedError("overloaded function requires an implementation")


def overload(func):
    _overloads.setdefault(_key(func), []).append(func)
    return _overload_dummy


def get_overloads(func):
    return list(_overloads.get(_key(func), ()))
