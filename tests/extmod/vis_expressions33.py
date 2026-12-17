# requires: vis-profile

import ast
import sys


def parse(text):
    return ast.parse(text, mode="eval").body


def invalid(text, mode="eval"):
    try:
        ast.parse(text, mode=mode)
    except SyntaxError:
        return
    raise AssertionError(text)


if sys.implementation.name == "micropython" or sys.version_info[:2] >= (3, 12):
    node = parse("f'{x = # comment\n !r  :02}'")
    assert node.values[0].value == "x = \n "
    field = node.values[1]
    assert field.conversion == ord("r") and field.format_spec.col_offset == 5
    assert parse("f'{(a # note\n + b)=}'").values[0].value == "(a \n + b)="
    assert parse("f'{x!s # note\n}'").values[0].conversion == ord("s")
    assert parse("f'{x:{y:{z}}}'").values[0].format_spec.values[0].value.id == "y"
    text = parse('"" f"b" ""').values[0]
    assert (text.col_offset, text.end_col_offset) == (0, 10)
    invalid("f'{x:{y:{z:{w}}}}'")
    invalid("f'{x \\}'")
    assert parse("f'{x}' u'tail'").values[-1].kind == "u"
    assert parse("u'head' f'{x}' 'tail'").values[-1].kind is None

node = parse("sum(x ** -2 ** y async for x, *xs in rows for y in xs if not x is y)")
gen = node.args[0]
assert isinstance(gen.elt.right.operand.op, ast.Pow)
assert isinstance(gen.generators[1].ifs[0].operand.ops[0], ast.Is)
assert isinstance(gen.generators[0].target.elts[1].ctx, ast.Store)
invalid("sum(x for x in xs,)")
invalid("sum(0, x for x in xs)")
invalid("class C(x for x in xs): pass", "exec")
assert isinstance(ast.parse("class C((x for x in xs)): pass").body[0].bases[0], ast.GeneratorExp)
invalid("def f(x: *Ts): pass", "exec")
invalid("def f(**kw: *Ts): pass", "exec")
if sys.implementation.name == "micropython" or sys.version_info[:2] >= (3, 11):
    assert isinstance(
        ast.parse("def f(*xs: *Ts): pass").body[0].args.vararg.annotation, ast.Starred
    )
print("ok")
