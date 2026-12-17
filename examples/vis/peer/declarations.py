"""Small, inert subset of session_state declarations. Never run checkpoint text."""

import json
import math
import re

try:
    from uweakref import ref
except ImportError:
    from weakref import ref

TRACKED = 512
_MODULES = {"math": math, "json": json, "re": re}
_MATH = {name: getattr(math, name) for name in dir(math) if not name.startswith("_")}
_MEMBERS = {
    "math": _MATH,
    "json": {"loads": json.loads, "dumps": json.dumps, "load": json.load, "dump": json.dump},
    "re": {
        name: getattr(re, name)
        for name in ("compile", "match", "search", "sub")
        if hasattr(re, name)
    },
}
_KEYWORDS = "False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield".split()
_TOKEN = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*|[0-9]+|[()+*/.,=:-]")
_OPS = {
    "+": lambda x, y: x + y,
    "-": lambda x, y: x - y,
    "*": lambda x, y: x * y,
    "/": lambda x, y: x / y,
}


def require(condition):
    if not condition:
        raise ValueError("Unsupported checkpoint declaration")


def identifier(token):
    require(
        token
        and token not in _KEYWORDS
        and not token.startswith("__")
        and (token[0].isalpha() or token[0] == "_")
    )
    return token


def number(token):
    require(token.isdigit() and (len(token) == 1 or token[0] != "0"))
    return int(token)


def lookup(name, args, scope):
    if name in args:
        return args[name]
    if name in scope:
        return scope[name]
    # A reference only. Calls still require an imported math function.
    if name == "len":
        return len
    raise NameError(name)


def math_function(value):
    return callable(value) and any(value is item for item in _MATH.values())


def math_call(module, member, arg, args, scope):
    target = lookup(module, args, scope)
    if member:
        require(target is math)
        target = _MATH[member]
    else:
        require(math_function(target))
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
        elif (
            not level
            and token in _OPS
            and (split is None or token in ("+", "-") or tokens[split] in ("*", "/"))
        ):
            split = i
    require(not level)
    if split is not None:
        op = _OPS[tokens[split]]
        left = expression(tokens[:split], scope, imports, depth + 1)
        right = expression(tokens[split + 1 :], scope, imports, depth + 1)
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
        require(math_function(imports.get(name)))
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
        if tokens[i : i + 1] == ["="]:
            require(i + 1 < len(tokens))
            defaults[key] = number(tokens[i + 1])
            i += 2
        else:
            require(not defaults)
        if tokens[i : i + 1] != [","]:
            break
        i += 1
    require(tokens[i : i + 3] == [")", ":", "return"])
    body = expression(tokens[i + 3 :], scope, imports)

    def call(*args, **kwargs):
        bound = defaults.copy()
        if len(args) > len(params):
            raise TypeError("Too many arguments")
        bound.update(zip(params, args))
        for key in kwargs:
            if key not in params[len(args) :]:
                raise TypeError("Unexpected or duplicate argument")
        bound.update(kwargs)
        if len(bound) != len(params):
            raise TypeError("Missing argument")
        return body(bound)

    return call


def code_lines(source):
    # The declaration grammar has no string literals.
    for line in source.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        code = line.split("#", 1)[0].rstrip(" \t")
        if code:
            yield code


def tokenize(source):
    require(type(source) is str and 0 < len(source) <= 1024 and "\x00" not in source)
    lines = list(code_lines(source))
    require(lines and source.startswith(lines[0]))
    source = lines[0]
    if len(lines) > 1:
        require(
            len(lines) == 2
            and lines[0].rstrip().endswith(":")
            and lines[1].startswith((" ", "\t"))
        )
        source = " ".join(lines)
    tokens = []
    while source:
        # MicroPython regex repetition consumes stack for each character.
        match = _TOKEN.match(source[:65])
        require(match and len(tokens) < 64)
        token = match.group(0)
        require(len(token) <= 64)
        tokens.append(token)
        source = source[len(token) :].lstrip(" \t")
    return tokens


def parse(source, scope, imports):
    tokens = tokenize(source)
    if tokens[0] == "def":
        require(len(tokens) >= 7)
        return identifier(tokens[1]), function(tokens, scope, imports)
    if tokens[0] == "from":
        require(len(tokens) >= 4 and tokens[2] == "import")
        members = _MEMBERS.get(tokens[1])
        name = tokens[3]
        require(members and name in members)
        value = members[name]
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


def entry(segment, value):
    # A function can keep all constants from its block alive after deletion.
    # Keep identity for aliases without owning the function or its code.
    if segment.startswith("def"):
        value = ref(value)
    return segment, value


def capture(scope, injected, tracked):
    current = {}
    for name, (segment, held) in tracked.items():
        if name in injected or name not in scope:
            continue
        if segment.startswith("def"):
            held = held()
            if held is None:
                continue
        if scope[name] is held:
            current[name] = held
    for name in current:
        segment = tracked[name][0]
        if segment.startswith("def"):
            # A later block may have dropped the import the helper needs.
            try:
                parse(segment, scope, current)
            except (ValueError, RuntimeError):
                continue
        yield [name, segment]


def helper_call(rhs, pending):
    # Only a local helper on a literal integer. Its arithmetic must not
    # dispatch to arbitrary globals via overloaded operators.
    call = tokenize(rhs)
    require(len(call) == 4 and call[1] == "(" and call[2].isdigit() and call[3] == ")")
    require(call[0] in pending)
    tokens = tokenize(pending[call[0]][0])
    require(tokens[0] == "def")
    start = tokens.index("return") + 1
    params = tokens[3 : start - 3]
    for i in range(start, len(tokens)):
        token = tokens[i]
        if token in params or token.isdigit() or token in _OPS or token in ("(", ")", "."):
            continue
        if tokens[i - 1] == ".":
            continue  # parse already checked the math member
        require(token in pending)
        target = pending[token][1]
        require(target is math or (tokens[i + 1 : i + 2] == ["("] and math_function(target)))


def assignment(segment, pending):
    """Return a single target. Refuse ambiguous boundaries and multiple writes."""
    parts = segment.split("=", 1)
    require(len(parts) == 2)
    name = parts[0].rstrip(" \t")
    require(name and all(c == "_" or c.isalpha() or c.isdigit() for c in name))
    rhs = parts[1].lstrip(" \t")
    require(rhs and "\\" not in rhs and "\n" not in rhs)
    if rhs[0] in ("'", '"'):
        require(rhs.count(rhs[0]) == 2 and rhs[-1] == rhs[0])
    elif not all(c == "_" or c.isalpha() or c.isdigit() for c in rhs):
        helper_call(rhs, pending)
    return name


def record(source, scope, tracked):
    """Keep top-level declarations among simple assignments, never the assignments."""
    if len(source) > 65536 or ("def" not in source and "import" not in source):
        return
    segments = []
    for line in code_lines(source):
        if line.startswith((" ", "\t")):
            if not segments or not segments[-1].endswith(":"):
                return
            segments[-1] += "\n" + line
        else:
            if len(segments) >= TRACKED:
                return
            segments.append(line)
    pending = {}
    for segment in segments:
        try:
            words = segment.split(None, 1)
            if not words or words[0] not in ("import", "from", "def"):
                pending.pop(assignment(segment, pending), None)
                continue
            name, expected = parse(segment, scope, scope)
            pending.pop(name, None)
        except (ValueError, RuntimeError):
            return
        value = scope.get(name)
        if segment.startswith("def"):
            if (
                type(value) is not type(record)
                or value.__name__ != name
                or value.__globals__ is not scope
            ):
                continue
        elif value is not expected:
            continue
        pending[name] = (segment, value)
    for name in pending:
        tracked[name] = entry(*pending[name])
        if len(tracked) > TRACKED:
            tracked.pop(next(iter(tracked)))
