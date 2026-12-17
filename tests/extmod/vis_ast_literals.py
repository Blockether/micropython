# requires: vis-profile

import ast


def parse(text):
    return ast.parse(text, mode="eval").body


node = parse("Literal[-1, 0]")
negative, zero = node.slice.elts
assert isinstance(negative, ast.UnaryOp) and isinstance(negative.op, ast.USub)
assert isinstance(negative.operand, ast.Constant) and negative.operand.value == 1
assert zero.value == 0
assert ast.unparse(node) == "Literal[-1, 0]"
assert isinstance(parse("+2").op, ast.UAdd)
assert (
    ast.unparse(parse("Literal[-0x_FF, +1_000, 0_0, 0o7, 0b10]"))
    == "Literal[-255, +1000, 0, 7, 2]"
)
for text in ("match[case, type]", "Literal[True, False, None]", "Literal[-1] | None"):
    assert ast.unparse(parse(text)) == text

for text in (
    "list[class]",
    "async.X",
    "pkg.return",
    "pkg.None",
    "Literal[01]",
    "Literal[-0_1]",
    "Literal[1__2]",
    "Literal[1_]",
    "Literal[+]",
):
    try:
        parse(text)
    except SyntaxError:
        continue
    raise AssertionError(text)
print("ok")
