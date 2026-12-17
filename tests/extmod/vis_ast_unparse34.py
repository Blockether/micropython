# requires: vis-profile

import ast
import sys


def check(source):
    tree = ast.parse(source)
    code = ast.unparse(tree)
    assert ast.dump(ast.parse(code)) == ast.dump(tree), code


for inner in (
    "lambda a, b=1: a + b",
    "callback := lambda: (n := 2)",
    "(lambda: x) if flag else (lambda: y)",
    "(a ** -b) ** -(c ** d)",
    "(a < b) == (c and (d and e))",
):
    for outer in (
        'f"{(%)!r:>{width}}"',
        'f"{x:{(%)}}"',
        "lambda x=(%): x",
        "(result := (%))",
        "[(%)(x) for x in xs]",
        "x[(%):stop]",
        "a ** (%) ** b",
    ):
        check(outer.replace("%", inner))

check("f'{f\"{(lambda: (n := 2))()}\"!r:{width}}'")

# Python 3.12 unparse also loses escaped braces in format specs and the
# kind of a Unicode literal concatenated with an f-string.
if sys.implementation.name == "micropython":
    for source in (
        r'f"{x:\x7bwidth\x7d}"',
        r'f"{x:{(width := 3):\x7d}}"',
        r'f"{{{(lambda: x)():\x7b{width}}}}"',
        'u"{a}" f"{x}" u"tail"',
        'u"text" f""',
    ):
        check(source)

print("ok")
