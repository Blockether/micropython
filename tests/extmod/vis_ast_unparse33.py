# requires: vis-profile

import ast
import sys


def check(source):
    tree = ast.parse(source, type_comments=True)
    code = ast.unparse(tree)
    assert ast.dump(ast.parse(code, type_comments=True)) == ast.dump(tree), code


# Parentheses must preserve grouping, even for overloaded associative operators.
for inner in ("a + b", "a ** b", "-a", "a < b", "a and b", "lambda: a", "await a", "x := y"):
    for outer in ("x + (%)", "(%) ** z", "x ** (%)", "(%).attr", "x if (%) else y", "await (%)"):
        check(outer.replace("%", inner))

for source in (
    "1e999j",
    "x = 1  # type: int",
    "x = 1  # type: ignore[assignment]",
    "def f(x):  # type: (int) -> str\n return str(x)",
    "async def f():\n async for x in xs:  # type: T\n  async with lock() as obj:  # type: Lock\n   pass",
    "async def f():\n return (await a()) ** -b ** c + (await (x + y)).attr",
    "(a and b) and (c and d)",
    "(a < b) == (c < d)",
    "(x if a else y) if (b if c else d) else (lambda: z)",
    "f'{(x := y)!r:>{width}}'",
    "type Alias[T: (str, bytes), *Ts] = tuple[T, *Ts]",
    "match x:\n case (1 | 2) as y if y:\n  pass",
    "try:\n pass\nexcept* (A, B) as e:\n raise e",
):
    check(source)

# Python 3.12's own unparser drops parameter comments and can split a
# single tuple manager into several managers. Keep the parsed tree here.
if sys.implementation.name == "micropython":
    # An edit can introduce a signed constant without a UnaryOp wrapper.
    power = ast.parse("x ** 2", mode="eval")
    power.body.left = ast.Constant(-3)
    assert ast.unparse(power) == "(-3) ** 2"
    check("def f(x, # type: X\n /, *args, # type: A\n y=1, # type: Y\n **kw # type: K\n): pass")
    for manager in ("()", "(x,)", "(x, y)", "(x for x in xs)", "(yield x)"):
        check("async with (" + manager + "):\n pass")

print("ok")
