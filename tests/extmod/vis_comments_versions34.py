# requires: vis-profile

import ast


def rejects(source, error=SyntaxError, **kwargs):
    try:
        ast.parse(source, type_comments=True, **kwargs)
    except error:
        return
    raise AssertionError(source)


source = "def f():\n try: pass\n except E: é = 1 # type: Entier"
fn = ast.parse(source, type_comments=True).body[0]
block = fn.body[0]
handler = block.handlers[0]
for node in (fn, block, handler, handler.body[0]):
    assert node.end_col_offset == len(source.split("\n")[-1].encode())

for prefix in ("with ", "async with "):
    tail = ": # type: T\n pass"
    rejects(prefix + "(a as b)" + tail)
    for items in ("(a,)", "(a, b)"):
        node = ast.parse(prefix + items + tail, type_comments=True).body[0]
        assert len(node.items) == 1 and node.type_comment == "T"
        assert isinstance(node.items[0].context_expr, ast.Tuple)
    assert len(ast.parse(prefix + "(a, b): pass", type_comments=True).body[0].items) == 2

# Interactive simple statements stop at their first logical newline.
assert (
    ast.parse("x = 1\n# type: T", mode="single", type_comments=True).body[0].type_comment is None
)
rejects("if x: pass\n# type: T", mode="single")
rejects("x = 1\n# type: T")
for src, expected in (("x=1 #type:", None), ("x=1 #type:\n", ""), ("x=1 \\\n # type: T", "T")):
    assert ast.parse(src, mode="single", type_comments=True).body[0].type_comment == expected


for src, mode in (("n", "eval"), ("(n) -> T", "func_type")):
    assert ast.parse(src + " # type:", mode=mode, type_comments=True)
    rejects(src + " # type:\n", mode=mode)


class Minor:
    def __index__(self):
        return 6


assert ast.parse("async = 1", feature_version=(3, Minor())).body[0].targets[0].id == "async"
rejects("pass", OverflowError, feature_version=1 << 31)
rejects("pass", OverflowError, feature_version=-(1 << 31) - 1)
expr = ast.parse('f"é={await + async = }"', mode="eval", feature_version=6).body
assert expr.values[0].value == "é=await + async = "
assert expr.values[1].value.left.id == "await"
expr = ast.parse('f"{await=:{async=}}"', mode="eval", feature_version=6).body
assert expr.values[1].format_spec.values[0].value == "async="
rejects('f"{await:{async}}"', mode="eval", feature_version=6)
rejects('f"{obj.async:10}"', mode="eval", feature_version=6)
print("ok")
