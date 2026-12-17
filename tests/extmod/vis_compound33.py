# requires: vis-profile

import ast

source = """@decorator
async def consume(items, /, *args: *Ts):
    async with (manager(item) async for item in items):
        try:
            async for item in items:
                await process(item)
        except* (ValueError, KeyError) as errors:
            raise Failed from errors
        except* OSError: pass
        else: return True
        finally: await cleanup()
"""
fn = ast.parse(source).body[0]
assert isinstance(fn, ast.AsyncFunctionDef) and fn.lineno == 2
assert isinstance(fn.args.vararg.annotation, ast.Starred)
manager = fn.body[0]
assert isinstance(manager, ast.AsyncWith)
assert manager.items[0].context_expr.generators[0].is_async == 1
block = manager.body[0]
assert isinstance(block, ast.TryStar) and block.end_lineno == 11
first, second = block.handlers
assert first.name == "errors" and first.body[0].cause.id == "errors"
assert first.end_lineno == 8 and second.lineno == 9
assert block.orelse[0].value.value and isinstance(block.finalbody[0].value, ast.Await)

for expr in ("()", "(*items,)", "(x := cm, other)"):
    items = ast.parse("with " + expr + ": pass").body[0].items
    assert len(items) == 1 and isinstance(items[0].context_expr, ast.Tuple)
items = ast.parse("with (a as *x, b as y,): pass").body[0].items
assert len(items) == 2 and isinstance(items[0].optional_vars.value.ctx, ast.Store)
subject = ast.parse("match a := x, *xs:\n case _: pass").body[0].subject
assert isinstance(subject.elts[0], ast.NamedExpr) and isinstance(subject.elts[1], ast.Starred)

for bad in (
    "with (x := cm as y): pass",
    "async with (a as x, b := y): pass",
    "try: pass\nexcept* E: pass\nexcept F: pass",
    "try: pass\nexcept*: pass",
    "async def f(x: *T): pass",
    "def f(**kw: *T): pass",
    "class C(x for x in items): pass",
    "async def f(): return yield x",
    "async for x in yield y: pass",
    "match *x:\n case _: pass",
):
    try:
        ast.parse(bad)
    except SyntaxError:
        pass
    else:
        raise AssertionError(bad)
print("ok")
