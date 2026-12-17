# requires: vis-profile

import ast

source = """# type: ignore[file]
x = '# type: ignore' #type: str\x20\x20
y = (1 +
     2) # type: int
z = '''text
# type: ignore
''' # type: ignore # note
async def f(a, # type: int
            b=(1, 2), # type: tuple
            *args, # type: str
            **kw # type: object
            ):
    # doc
    # type: (...) -> None
    async for v in rows: # type: Row
        async with lock() as obj: # type: Lock
            pass #type:ignore
"""
tree = ast.parse(source, type_comments=True)
x, y, z, fn = tree.body
assert x.type_comment == "str  " and x.end_col_offset == len(source.split("\n")[1])
assert y.type_comment == "int" and z.type_comment is None
assert [(i.lineno, i.tag) for i in tree.type_ignores] == [
    (1, "[file]\n"),
    (7, " # note"),
    (17, ""),
]
args = fn.args
assert [a.type_comment for a in args.args] == ["int", "tuple"]
assert args.vararg.type_comment == "str" and args.kwarg.type_comment == "object"
assert fn.type_comment == "(...) -> None"
assert fn.body[0].type_comment == "Row" and fn.body[0].body[0].type_comment == "Lock"
assert not ast.parse(source).type_ignores and ast.parse(source).body[0].type_comment is None

module = ast.parse("def g(): # type: () -> str\r\n    a=1; b=2 #type: ignored", type_comments=True)
g = module.body[0]
assert g.type_comment == "() -> str"
assert g.body[0].type_comment is None and g.body[1].type_comment == "ignored"
assert ast.parse("1 # type: ignore", mode="eval", type_comments=True).body.value == 1

loop = ast.parse(
    "for x in xs: # type: Item\n with obj: # type: Obj\n  pass", type_comments=True
).body[0]
assert loop.type_comment == "Item" and loop.body[0].type_comment == "Obj"
line = "é = 1 # type: Résultat"
assert ast.parse(line.encode(), type_comments=True).body[0].end_col_offset == len(line.encode())
params = (
    ast.parse("def f(x, # type: X\n /, *, y=1 # type: Y\n): pass", type_comments=True).body[0].args
)
assert params.posonlyargs[0].type_comment == "X" and params.kwonlyargs[0].type_comment == "Y"

for bad in (
    "pass # type: int",
    "# type: int",
    "x: int = 1 # type: int",
    "x = (1 # type: int\n)",
    "def f(): # type: () -> int\n # type: () -> int\n pass",
    "def f(*, # type: str\n x): pass",
):
    try:
        ast.parse(bad, type_comments=True)
    except SyntaxError:
        continue
    raise AssertionError(bad)
print("ok")
