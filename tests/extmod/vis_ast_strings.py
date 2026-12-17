# requires: vis-profile

import ast


def literal(source):
    return ast.parse("Literal[" + source + "]", mode="eval").body.slice


assert literal(r"'\0\7\12\1012\778'").value == "\x00\x07\nA2?8"
assert literal("'a' \"b\"'' '☃'").value == "ab☃"
assert literal(r"'\1' '23'").value == "\x0123"
assert literal("'a'\n'b', 'c'").elts[1].value == "c"
for source in ("'a' 'unfinished", "'a'\n'b'", "'a' '\\", r"'a' '\x1'"):
    try:
        ast.parse(source, mode="eval")
    except SyntaxError:
        pass
    else:
        raise AssertionError(source)

items = literal(", ".join(["-1"] * 1024)).elts
assert len(items) == 1024 and all(item.operand.value == 1 for item in items)
print("ok")
