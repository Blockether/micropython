"""Python tokens with UTF-8 byte columns and logical line boundaries."""

_PAIRS = {"(": ")", "[": "]", "{": "}"}
_LONG = tuple(op.encode() for op in ("...", "**=", "//=", "<<=", ">>="))
_DOUBLE = tuple(op.encode() for op in (
    "->", ":=", "==", "!=", "<=", ">=", "**", "//", "<<", ">>", "+=", "-=", "*=",
    "@=", "/=", "%=", "&=", "|=", "^=",
))


def _letter(c):
    return 65 <= c <= 90 or 97 <= c <= 122 or c == 95 or c >= 128


def _digits(data, i):
    while 48 <= data[i] <= 57 or data[i] == 95:
        i += 1
    return i


def _number(data, i):
    if data[i] == 48 and data[i + 1] in b"xXbBoO":
        i += 2
        while data[i] in b"0123456789abcdefABCDEF_":
            i += 1
        return i
    i = _digits(data, i)
    if data[i] == 46:
        i = _digits(data, i + 1)
    if data[i] in b"eE":
        i += 1
        if data[i] in b"+-":
            i += 1
        i = _digits(data, i)
    if data[i] in b"jJ":
        i += 1
    return i


def _field(data, i, size):
    # PEP 701: a replacement expression can reuse the outer quote,
    # include comments and contain further formatted strings.
    depth = 1
    while i < size:
        c = data[i]
        if c in b"'\"":
            prefix = data[i - 2:i].lower()
            i = _string(data, i, size, prefix.endswith(b"f") or prefix == b"fr")
            continue
        if c == 35:
            i = data.find(b"\n", i)
            if i < 0:
                break
        elif c == 123:
            depth += 1
        elif c == 125:
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    raise SyntaxError("unclosed f-string field")


def _string(data, i, size, formatted=False):
    quote = data[i]
    triple = quote == data[i + 1] == data[i + 2]
    i += 3 if triple else 1
    while i < size:
        if data[i] == quote:
            if not triple:
                return i + 1
            if data[i + 1] == data[i + 2] == quote:
                return i + 3
        elif formatted and data[i] == 123:
            if data[i + 1] == 123:
                i += 2
            else:
                i = _field(data, i + 1, size)
            continue
        elif data[i] == 92 and not (formatted and data[i + 1] == 123):
            i += 1
        elif data[i] == 10 and not triple:
            break
        i += 1
    raise SyntaxError("unterminated string literal")


def tokenize(source):
    if isinstance(source, str):
        source = source.encode()
    if b"\x00" in source:
        raise SyntaxError("source contains null bytes")
    source = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    size = len(source)
    # Sentinels allow lookahead even at the last byte.
    data = source + b"\x00\x00\x00"
    tokens = []
    stack = []
    indents = [0]
    line = 1
    i = base = 0
    logical_start = True
    while i < size:
        if logical_start:
            width = 0
            while data[i] in b" \t\f":
                if data[i] == 9:
                    width += 8 - width % 8
                elif data[i] == 12:
                    width = 0
                else:
                    width += 1
                i += 1
            if data[i] not in b"#\n\x00":
                if width > indents[-1]:
                    indents.append(width)
                    tokens.append(("<indent>", line, 0, line, i - base))
                while width < indents[-1]:
                    indents.pop()
                    tokens.append(("<dedent>", line, i - base, line, i - base))
                if width != indents[-1]:
                    raise SyntaxError("unindent does not match outer indentation")
                logical_start = False
        c = data[i]
        if c in b" \t\f\x00":
            i += 1
            continue
        if c == 35:
            i = data.find(b"\n", i)
            if i < 0:
                i = size
            continue
        if c == 10 or c == 92:
            if c == 92:
                i += 1
                if data[i] != 10 or i + 1 == size:
                    raise SyntaxError("invalid line continuation")
            elif not stack and not logical_start:
                tokens.append(("\n", line, i - base, line, i - base + 1))
                logical_start = True
            line += 1
            i += 1
            base = i
            continue
        start, row, col = i, line, i - base
        if _letter(c):
            i += 1
            while _letter(data[i]) or 48 <= data[i] <= 57:
                i += 1
            if data[i] in b"'\"" and data[start:i].lower() in (
                b"r", b"b", b"f", b"u", b"br", b"rb", b"fr", b"rf"
            ):
                i = _string(data, i, size, b"f" in data[start:i].lower())
        elif c in b"'\"":
            i = _string(data, i, size)
        elif 48 <= c <= 57 or (c == 46 and 48 <= data[i + 1] <= 57):
            i = _number(data, i)
        else:
            text = chr(c)
            if text in _PAIRS:
                stack.append(_PAIRS[text])
            elif text in (")", "]", "}") and (not stack or stack.pop() != text):
                raise SyntaxError("unmatched closing bracket")
            i += 1
            if data[start:start + 3] in _LONG:
                i += 2
            elif data[start:start + 2] in _DOUBLE:
                i += 1
        raw = data[start:i]
        if b"\n" in raw:
            line += raw.count(b"\n")
            base = start + raw.rfind(b"\n") + 1
        tokens.append((raw.decode(), row, col, line, i - base))
    if stack:
        raise SyntaxError("unclosed bracket")
    if not logical_start:
        tokens.append(("\n", line, size - base, line, size - base))
    for _ in indents[1:]:
        tokens.append(("<dedent>", line, size - base, line, size - base))
    tokens.append(("", line, size - base, line, size - base))
    return tokens
