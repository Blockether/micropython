# requires: vis-profile

import ast
import sys


def rejects(source, version, error, mode="exec"):
    try:
        ast.parse(source, mode=mode, feature_version=version)
    except error:
        return
    raise AssertionError((source, version))


for minor, source in (
    (5, "x @= y"),
    (5, "async def f(): await work()"),
    (6, "async def f(): return [x async for x in it]"),
    (6, "x: int = 0"),
    (6, "x = 0x_FF"),
    (7, "await work()"),
    (7, "async for x in it: pass"),
    (8, "def f(x, /): pass"),
    (8, "if (x := f()): pass"),
    (10, "match x:\n case _: pass"),
    (11, "try: pass\nexcept* E: pass"),
    (12, "type Alias = int"),
    (12, "class C[T]: pass"),
    (12, "async def f[T](x: T): return x"),
):
    rejects(source, (3, minor - 1), SyntaxError)
    assert isinstance(ast.parse(source, feature_version=minor), ast.Module)

rejects("x @ y", 4, SyntaxError, "eval")
rejects("lambda x, /: x", 7, SyntaxError, "eval")
assert ast.parse(b"type A[T] = list[T]", feature_version=(3, 12)).body[0].name.id == "A"
# CPython 3.12's feature_version does not restore the older f-string parser.
assert ast.parse('f"{d["key"]}"', mode="eval", feature_version=11).body
assert ast.parse("x_1 = '1_000' # 1_000", feature_version=(3, 4)).body
rejects("pass", (2, 7), ValueError)
rejects("pass", (3,), ValueError)
rejects("pass", "10", TypeError)
rejects("pass", (3, "10"), TypeError)

# Unlike compile(), this parser has a bounded set of supported grammars.
if sys.implementation.name == "micropython":
    for unsupported in (3, -1, 13, (3, 13)):
        rejects("pass", unsupported, ValueError)

print("ok")
