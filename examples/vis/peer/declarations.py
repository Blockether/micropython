"""Small, inert subset of session_state declarations. Never run checkpoint text."""

import json
import math
import re

TRACKED = 512
_MODULES = {"math": math, "json": json}
_MATH = {name: getattr(math, name) for name in dir(math) if not name.startswith("_")}
_KEYWORDS = "False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield".split()
_TOKEN = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*|[0-9]+|[()+*/.,=:-]")
_OPS = {"+": lambda x, y: x + y, "-": lambda x, y: x - y,
        "*": lambda x, y: x * y, "/": lambda x, y: x / y}


def require(condition):
    if not condition:
        raise ValueError("Unsupported checkpoint declaration")


def identifier(token):
    require(token and token not in _KEYWORDS and not token.startswith("__")
            and (token[0].isalpha() or token[0] == "_"))
    return token


def number(token):
    require(token.isdigit() and (len(token) == 1 or token[0] != "0"))
    return int(token)


def lookup(name, args, scope):
    if name in args:
        return args[name]
    if name not in scope:
        raise NameError(name)
    return scope[name]


def math_call(module, member, arg, args, scope):
    target = lookup(module, args, scope)
    if member:
        require(target is math)
        target = _MATH[member]
    else:
        require(any(target is item for item in _MATH.values()))
    return target(arg(args))


def expression(tokens, scope, imports, depth=0):
    """Build closures for arithmetic, names and unary math calls only."""
    require(tokens and depth < 16)
    level = 0
    split = None
    for i, token in enumerate(tokens):
        if token == "(":
            level += 1
        elif token == ")":
            level -= 1
            require(level >= 0)
        elif not level and token in _OPS and (split is None or token in ("+", "-")
                                               or tokens[split] in ("*", "/")):
            split = i
    require(not level)
    if split is not None:
        op = _OPS[tokens[split]]
        left = expression(tokens[:split], scope, imports, depth + 1)
        right = expression(tokens[split + 1:], scope, imports, depth + 1)
        return lambda args: op(left(args), right(args))
    if len(tokens) == 1:
        if tokens[0].isdigit():
            value = number(tokens[0])
            return lambda args: value
        name = identifier(tokens[0])
        return lambda args: lookup(name, args, scope)
    require(tokens[-1] == ")")
    if tokens[0] == "(":
        return expression(tokens[1:-1], scope, imports, depth + 1)
    name = identifier(tokens[0])
    member = None
    if tokens[1] == ".":
        member = tokens[2]
        require(imports.get(name) is math and callable(_MATH.get(member)))
        tokens = tokens[2:]
    else:
        require(any(imports.get(name) is item for item in _MATH.values() if callable(item)))
    require(len(tokens) > 2 and tokens[1] == "(")
    arg = expression(tokens[2:-1], scope, imports, depth + 1)
    return lambda args: math_call(name, member, arg, args, scope)


def function(tokens, scope, imports):
    require(tokens[2] == "(")
    params = []
    defaults = {}
    i = 3
    while i < len(tokens) and tokens[i] != ")":
        key = identifier(tokens[i])
        require(key not in params)
        params.append(key)
        i += 1
        if tokens[i:i + 1] == ["="]:
            require(i + 1 < len(tokens))
            defaults[key] = number(tokens[i + 1])
            i += 2
        else:
            require(not defaults)
        if tokens[i:i + 1] != [","]:
            break
        i += 1
    require(tokens[i:i + 3] == [")", ":", "return"])
    body = expression(tokens[i + 3:], scope, imports)

    def call(*args, **kwargs):
        bound = defaults.copy()
        if len(args) > len(params):
            raise TypeError("Too many arguments")
        bound.update(zip(params, args))
        for key in kwargs:
            if key not in params[len(args):]:
                raise TypeError("Unexpected or duplicate argument")
        bound.update(kwargs)
        if len(bound) != len(params):
            raise TypeError("Missing argument")
        return body(bound)

    return call


def parse(source, scope, imports):
    require(type(source) is str and 0 < len(source) <= 1024 and "\x00" not in source)
    lines = source.split("\n")
    if len(lines) > 1:
        require(len(lines) == 2 and lines[0].rstrip().endswith(":")
                and lines[1].startswith((" ", "\t")))
        source = " ".join(lines)
    tokens = []
    while source:
        # MicroPython regex repetition consumes stack for each character.
        match = _TOKEN.match(source[:65])
        require(match and len(tokens) < 64)
        token = match.group(0)
        require(len(token) <= 64)
        tokens.append(token)
        source = source[len(token):].lstrip(" \t")
    if tokens[0] == "def":
        require(len(tokens) >= 7)
        return identifier(tokens[1]), function(tokens, scope, imports)
    if tokens[0] == "from":
        require(tokens[:3] == ["from", "math", "import"] and len(tokens) >= 4)
        name = tokens[3]
        require(name in _MATH)
        value = _MATH[name]
        tail = tokens[4:]
    else:
        require(len(tokens) >= 2 and tokens[0] == "import" and tokens[1] in _MODULES)
        name = tokens[1]
        value = _MODULES[name]
        tail = tokens[2:]
    if tail:
        require(len(tail) == 2 and tail[0] == "as")
        name = identifier(tail[1])
    return name, value


def capture(scope, injected, tracked):
    current = {name: held for name, (_, held) in tracked.items()
               if name not in injected and name in scope and scope[name] is held}
    for name in current:
        segment = tracked[name][0]
        if segment.startswith("def"):
            # A later block may have dropped the import the helper needs.
            try:
                parse(segment, scope, current)
            except (ValueError, RuntimeError):
                continue
        yield [name, segment]


def record(source, scope, tracked):
    """Only a complete block of supported declarations proves their provenance."""
    if len(source) > 65536 or not source.lstrip().startswith(("import ", "from ", "def ")):
        return
    segments = []
    for line in source.split("\n"):
        if not line.strip():
            continue
        if line.startswith((" ", "\t")) and segments:
            segments[-1] += "\n" + line.rstrip()
        else:
            if len(segments) >= TRACKED:
                return
            segments.append(line.rstrip())
    try:
        parsed = [parse(segment, scope, scope) for segment in segments]
    except (ValueError, RuntimeError):
        return
    for (name, _), segment in zip(parsed, segments):
        if name in scope:
            tracked[name] = (segment, scope[name])
            if len(tracked) > TRACKED:
                tracked.pop(next(iter(tracked)))
