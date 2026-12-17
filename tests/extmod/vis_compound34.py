# requires: vis-profile

import ast


def reject(source, mode="exec"):
    try:
        ast.parse(source, mode=mode)
    except SyntaxError:
        return
    raise AssertionError(source)


def pattern(text):
    return ast.parse("match x:\n case " + text + ": pass").body[0].cases[0].pattern


for text in (
    "True.foo",
    "False()",
    "None[0]",
    "-True",
    "-'s'",
    "1j+2j",
    "1+(2j)",
    "'x'+1j",
    "{(1): x}",
    "{foo().bar: x}",
    "{1 .bar: x}",
    "{(A.B): x}",
    "{False.attr: x}",
    "_()",
    "_.a",
    "{**x, **y}",
    "C(x=a, b)",
):
    reject("match x:\n case " + text + ": pass")

assert isinstance(pattern('f"{v}"').value, ast.JoinedStr)
keys = pattern("{_.key: a, True: b, -1+2j: c, f'{v}': d}").keys
assert keys[0].value.id == "_" and keys[1].value is True
assert isinstance(keys[2].left, ast.UnaryOp) and keys[2].right.value == 2j
assert isinstance(keys[3], ast.JoinedStr)
# Duplicate bindings and keys are checked at compile time, not by ast.parse.
assert pattern("C(x=a, x=b)").kwd_attrs == ["x", "x"]
assert len(pattern("{1: a, 1: b}").keys) == 2
assert len(pattern("[a, a]").patterns) == 2

for source in (
    "if x: pass\nelse: pass\nelse: pass",
    "try: pass\nexcept E: pass\nexcept* E: pass",
    "try: pass\nfinally: pass\nfinally: pass",
    "def f(a, /, b, /): pass",
):
    reject(source)

for args in ("*x, *y", "**x, **y", "**x, y", "x, *y, z", "*x, **y, z"):
    reject("(" + args + ") -> int", "func_type")
assert len(ast.parse("(x, *y, **z) -> int", mode="func_type").argtypes) == 3
print("ok")
