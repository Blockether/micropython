# requires: vis-profile

import ast


def parse(source):
    return ast.parse(source, mode="eval").body


# Positional unpackings stay in args even after named keywords.
call = parse("f(first := x, *xs, k=(second := y), *ys, **d, z=3, **e)")
assert call.args[0].target.id == "first"
assert [arg.value.id for arg in call.args[1:]] == ["xs", "ys"]
assert [kw.arg for kw in call.keywords] == ["k", None, "z", None]
assert call.keywords[0].value.target.id == "second"

gen = parse("f(item := g(x) async for x, *ys in rows if (ok := test(x)) for y in ys)").args[0]
assert isinstance(gen, ast.GeneratorExp) and gen.col_offset == 1
assert gen.elt.target.id == "item"
assert [comp.is_async for comp in gen.generators] == [1, 0]
assert gen.generators[0].ifs[0].target.id == "ok"
assert isinstance(gen.generators[0].target.elts[1].value.ctx, ast.Store)
assert parse("data[i := .5, (j := 2):, ...]").slice.elts[0].value.value == 0.5
assert parse("....attr").value.value is Ellipsis

for source in (
    "f(x := .)",
    "f(. for x in xs)",
    "[x for x in .]",
    "a[.:.]",
    "..attr",
    "f(k=1, *xs, y := 2)",
    "f(**kw, *xs)",
    "f(x := y for y in ys, z)",
    "f(k=y := x)",
    "[x for y := x in xs]",
    "[x for x in xs if ok := x]",
    "{k := x: y for x in xs}",
    "a[i := 1:2]",
):
    try:
        parse(source)
    except SyntaxError:
        continue
    raise AssertionError(source)
print("ok")
