# requires: vis-profile

import ast
import sys


def parse(text):
    return ast.parse(text, mode="eval").body


node = parse("not a < -b**2 <= c and d is not None or e not in f")
assert isinstance(node.op, ast.Or)
comparison = node.values[0].values[0].operand
assert isinstance(comparison.ops[1], ast.LtE)
assert isinstance(comparison.comparators[0].operand.op, ast.Pow)
assert isinstance(node.values[0].values[1].ops[0], ast.IsNot)
assert isinstance(node.values[1].ops[0], ast.NotIn)
node = parse("lambda x, /, y=2, *args, z, **kw: f(x, *args, z=z, **kw)[1::2, ...] if x else y")
assert node.args.posonlyargs[0].arg == "x" and node.args.kw_defaults == [None]
assert node.body.body.slice.elts[0].step.value == 2
assert node.body.body.value.keywords[1].arg is None
node = parse("{x: y async for x, *xs in rows if x for y in xs if (ok := test(y))}")
assert node.generators[0].is_async == 1
assert isinstance(node.generators[0].target.elts[1].value.ctx, ast.Store)
assert node.generators[1].ifs[0].target.id == "ok"
assert isinstance(parse("sum(i for i in xs)").args[0], ast.GeneratorExp)
assert isinstance(parse("{*xs, 1}"), ast.Set)
assert parse("{**kw, 'a': 1}").keys[0] is None
assert isinstance(parse("[await f(x) async for x in xs]"), ast.ListComp)
assert isinstance(parse("(yield from xs)"), ast.YieldFrom)
node = parse("'hi' f'{{{x!r:>{width}}}} {y=}'")
assert node.values[0].value == "hi{" and node.values[1].conversion == 114
assert node.values[1].format_spec.values[1].value.id == "width"
assert node.values[2].value == "} y=" and node.values[3].conversion == 114
assert parse(r"b'\xff' rb'\n'").value == b"\xff\\n"
assert parse("1_0.5e+2 + 3j").right.value == 3j
# PEP 701 assigns each f-string part its own location.
if sys.implementation.name == "micropython" or sys.version_info[:2] >= (3, 12):
    assert parse("f'{x:>{width}}'").values[0].format_spec.values[1].col_offset == 6
    assert parse("f'{x=}'").values[0].col_offset == 3
for text in (
    "x := 1",
    "a +",
    "f(x=1, y)",
    "{x:}",
    "[x for 1 in xs]",
    "f'{x!q}'",
    "lambda x=1,y: y",
    "x, *y",
    "{x := 1:y}",
    "a[x:=1:2]",
):
    try:
        parse(text)
    except SyntaxError:
        continue
    raise AssertionError(text)
print("ok")
