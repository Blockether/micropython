"""Callable inspection and argument binding for MicroPython bytecode."""

import sys
from collections import OrderedDict
from _inspect import params as _params, generator as isgeneratorfunction


_empty = object()
_missing = object()


class _ParameterKind:
    def __init__(self, value, name):
        self.value = value
        self.name = name


class Parameter:
    empty = _empty
    POSITIONAL_ONLY = _ParameterKind(0, "POSITIONAL_ONLY")
    POSITIONAL_OR_KEYWORD = _ParameterKind(1, "POSITIONAL_OR_KEYWORD")
    VAR_POSITIONAL = _ParameterKind(2, "VAR_POSITIONAL")
    KEYWORD_ONLY = _ParameterKind(3, "KEYWORD_ONLY")
    VAR_KEYWORD = _ParameterKind(4, "VAR_KEYWORD")

    def __init__(self, name, kind, *, default=_empty, annotation=_empty):
        if not isinstance(name, str):
            raise TypeError("expected a parameter name")
        if (
            not name
            or name[0].isdigit()
            or any(not (c == "_" or c.isalpha() or c.isdigit() or ord(c) >= 128) for c in name)
        ):
            raise ValueError("invalid parameter name")
        if not isinstance(kind, _ParameterKind):
            raise ValueError("invalid parameter kind")
        if default is not _empty and kind in (self.VAR_POSITIONAL, self.VAR_KEYWORD):
            raise ValueError("variadic parameter cannot have a default")
        self.name = name
        self.kind = kind
        self.default = default
        self.annotation = annotation

    def replace(self, *, name=_missing, kind=_missing, default=_missing, annotation=_missing):
        return Parameter(
            self.name if name is _missing else name,
            self.kind if kind is _missing else kind,
            default=self.default if default is _missing else default,
            annotation=self.annotation if annotation is _missing else annotation,
        )

    def __str__(self):
        text = self.name
        if self.kind is self.VAR_POSITIONAL:
            text = "*" + text
        if self.kind is self.VAR_KEYWORD:
            text = "**" + text
        if self.annotation is not _empty:
            text += ": " + formatannotation(self.annotation)
        if self.default is not _empty:
            text += ("=" if self.annotation is _empty else " = ") + repr(self.default)
        return text


for _kind in (
    Parameter.POSITIONAL_ONLY,
    Parameter.POSITIONAL_OR_KEYWORD,
    Parameter.VAR_POSITIONAL,
    Parameter.KEYWORD_ONLY,
    Parameter.VAR_KEYWORD,
):
    setattr(_ParameterKind, _kind.name, _kind)


class BoundArguments:
    def __init__(self, signature, arguments):
        self.signature = signature
        self.arguments = arguments

    def apply_defaults(self):
        values = OrderedDict()
        for p in self.signature.parameters.values():
            if p.name in self.arguments:
                values[p.name] = self.arguments[p.name]
            elif p.default is not _empty:
                values[p.name] = p.default
            elif p.kind is p.VAR_POSITIONAL:
                values[p.name] = ()
            elif p.kind is p.VAR_KEYWORD:
                values[p.name] = {}
        self.arguments = values

    @property
    def args(self):
        result = []
        for p in self.signature.parameters.values():
            if p.name not in self.arguments or p.kind.value > 2:
                break
            if p.kind is p.VAR_POSITIONAL:
                result.extend(self.arguments[p.name])
            else:
                result.append(self.arguments[p.name])
        return tuple(result)

    @property
    def kwargs(self):
        result = {}
        gap = False
        for p in self.signature.parameters.values():
            if p.name not in self.arguments:
                gap = True
            elif p.kind is p.VAR_KEYWORD:
                result.update(self.arguments[p.name])
            elif p.kind is p.KEYWORD_ONLY or (gap and p.kind is p.POSITIONAL_OR_KEYWORD):
                result[p.name] = self.arguments[p.name]
        return result


class Signature:
    empty = _empty

    def __init__(self, parameters=None, *, return_annotation=_empty):
        self.parameters = OrderedDict()
        self.return_annotation = return_annotation
        previous = -1
        optional = False
        for p in parameters or ():
            if p.name in self.parameters or p.kind.value < previous:
                raise ValueError("invalid parameter order or duplicate name")
            previous = p.kind.value
            if previous < 2:
                if optional and p.default is _empty:
                    raise ValueError("required parameter follows default parameter")
                optional = p.default is not _empty
            self.parameters[p.name] = p

    def replace(self, *, parameters=_missing, return_annotation=_missing):
        return Signature(
            self.parameters.values() if parameters is _missing else parameters,
            return_annotation=self.return_annotation
            if return_annotation is _missing
            else return_annotation,
        )

    def __str__(self):
        parts = []
        slash = star = False
        for p in self.parameters.values():
            if slash and p.kind is not p.POSITIONAL_ONLY:
                parts.append("/")
            slash = p.kind is p.POSITIONAL_ONLY
            if p.kind is p.KEYWORD_ONLY and not star:
                parts.append("*")
            star = p.kind in (p.VAR_POSITIONAL, p.KEYWORD_ONLY)
            parts.append(str(p))
        if slash:
            parts.append("/")
        text = "(" + ", ".join(parts) + ")"
        if self.return_annotation is not _empty:
            text += " -> " + formatannotation(self.return_annotation)
        return text

    def bind(self, /, *args, **kwargs):
        return self._bind(args, kwargs, False)

    def bind_partial(self, /, *args, **kwargs):
        return self._bind(args, kwargs, True)

    def _bind(self, args, kwargs, partial):
        values = OrderedDict()
        i = 0
        for p in self.parameters.values():
            name = p.name
            if p.kind is p.VAR_POSITIONAL:
                if i < len(args):
                    values[name] = args[i:]
                    i = len(args)
            elif p.kind is p.VAR_KEYWORD:
                if kwargs:
                    values[name] = kwargs
                    kwargs = {}
            elif p.kind is not p.KEYWORD_ONLY and i < len(args):
                if p.kind is not p.POSITIONAL_ONLY and name in kwargs:
                    raise TypeError("multiple values for " + name)
                values[name] = args[i]
                i += 1
            elif p.kind is not p.POSITIONAL_ONLY and name in kwargs:
                values[name] = kwargs.pop(name)
            elif not partial and p.default is _empty:
                raise TypeError("missing required argument " + name)
        if i < len(args) or kwargs:
            raise TypeError("unexpected arguments")
        return BoundArguments(self, values)


def unwrap(func, *, stop=None):
    seen = []
    while hasattr(func, "__wrapped__") and not (stop and stop(func)):
        if any(func is f for f in seen):
            raise ValueError("wrapper loop")
        seen.append(func)
        func = func.__wrapped__
    return func


def signature(obj, *, follow_wrapped=True, eval_str=False):
    if not callable(obj):
        raise TypeError("expected callable")
    if follow_wrapped:
        obj = unwrap(obj, stop=lambda f: hasattr(f, "__signature__"))
    explicit = getattr(obj, "__signature__", None)
    if explicit is not None:
        if not isinstance(explicit, Signature):
            raise TypeError("invalid __signature__")
        return explicit
    for n, fn in enumerate((globals, abs, hasattr, setattr)):
        if type(obj) is type(fn):
            return Signature(Parameter("x%d" % i, Parameter.POSITIONAL_ONLY) for i in range(n))
    names, pos, defaults, kwdefaults, varargs, varkw = _params(obj)
    params = []

    # The compiler discards positional-only and variadic names.
    def unique(name):
        while name in names:
            name += "_"
        return name

    required = pos - len(defaults)
    for i in range(pos):
        kind = Parameter.POSITIONAL_OR_KEYWORD if names[i] else Parameter.POSITIONAL_ONLY
        default = _empty if i < required else defaults[i - required]
        params.append(Parameter(names[i] or unique("x%d" % i), kind, default=default))
    if varargs:
        params.append(Parameter(unique("args"), Parameter.VAR_POSITIONAL))
    for name in names[pos:]:
        default = (kwdefaults or {}).get(name, _empty)
        params.append(Parameter(name, Parameter.KEYWORD_ONLY, default=default))
    if varkw:
        params.append(Parameter(unique("kwargs"), Parameter.VAR_KEYWORD))
    return Signature(params)


class _Example:
    def method(self):
        pass


def _generator():
    yield None


def _enclose(x):
    return lambda: x


_method = type(_Example().method)
_closure = type(_enclose(None))
_generator_type = type(_generator())


def isgenerator(obj):
    return type(obj) is _generator_type


# MicroPython emits the same function and instance types for both.
iscoroutinefunction = isgeneratorfunction
iscoroutine = isgenerator


def isawaitable(obj):
    asyncio = sys.modules.get("asyncio")
    return (
        iscoroutine(obj)
        or hasattr(type(obj), "__await__")
        or isinstance(obj, getattr(asyncio, "Task", ()))
    )


def isfunction(obj):
    return type(obj) in (type(signature), _closure, type(_generator))


def ismethod(obj):
    return type(obj) is _method


def isroutine(obj):
    return (
        isfunction(obj)
        or ismethod(obj)
        or type(obj) in (type(abs), type(globals), type(hasattr), type(setattr), type(print))
    )


def isclass(obj):
    return isinstance(obj, type)


def ismodule(obj):
    return isinstance(obj, type(sys))


def getmro(cls):
    result = [cls]
    for base in getattr(cls, "__bases__", ()):
        for parent in getmro(base):
            if parent not in result:
                result.append(parent)
    return tuple(result)


def getattr_static(obj, name, default=_missing):
    if not isclass(obj):
        namespace = getattr(obj, "__dict__", {})
        if name in namespace:
            return namespace[name]
        obj = type(obj)
    for cls in getmro(obj):
        namespace = getattr(cls, "__dict__", {})
        if name in namespace:
            return namespace[name]
    if default is not _missing:
        return default
    raise AttributeError(name)


def formatannotation(annotation):
    if isclass(annotation):
        module = getattr(annotation, "__module__", "builtins")
        prefix = "" if module == "builtins" else module + "."
        return prefix + getattr(annotation, "__qualname__", annotation.__name__)
    return repr(annotation)


def cleandoc(doc):
    lines = doc.split("\n")
    for i, line in enumerate(lines):
        if "\t" in line:
            parts = line.split("\t")
            line = parts[0]
            for part in parts[1:]:
                line += " " * (8 - len(line) % 8) + part
            lines[i] = line
    indent = min([len(line) - len(line.lstrip()) for line in lines[1:] if line.strip()] or [0])
    lines = [lines[0].lstrip()] + [line[indent:] for line in lines[1:]]
    return "\n".join(lines).strip("\n")


def getdoc(obj):
    doc = getattr(obj, "__doc__", None)
    if isinstance(doc, str):
        return cleandoc(doc)


def getmembers(obj, predicate=None):
    result = []
    for name in dir(obj):
        value = getattr(obj, name)
        if predicate is None or predicate(value):
            result.append((name, value))
    return sorted(result)


def getsource(obj):
    source = getattr(obj, "__source__", None)
    if not isinstance(source, str):
        raise OSError("source code unavailable")
    return source
