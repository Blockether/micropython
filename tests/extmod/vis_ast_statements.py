# requires: vis-profile

import ast
import sys

source = """from ..tools import (first, second as alias,)
import os.path, sys as system
@decorate(1)
class Handler(Base, metaclass=Meta):
    async def run(self, it: Items) -> int:
        async with lock() as obj:
            async for x, y in it:
                if x: continue
                elif y: break
                else: pass
            else:
                return 0
        try:
            obj.x += 1
        except ValueError as exc:
            raise Error from exc
        else:
            assert obj.x, 'empty'
        finally:
            del obj.x
"""
module = ast.parse(source)
rel, imp, cls = module.body
assert rel.level == 2 and rel.names[1].asname == "alias"
assert imp.names[0].name == "os.path" and cls.keywords[0].arg == "metaclass"
assert cls.lineno == 4 and cls.end_lineno == 20
fn = cls.body[0]
assert isinstance(fn, ast.AsyncFunctionDef) and fn.returns.id == "int"
loop = fn.body[0].body[0]
assert isinstance(loop, ast.AsyncFor) and isinstance(loop.target.elts[1].ctx, ast.Store)
assert isinstance(loop.body[0].orelse[0].body[0], ast.Break)
block = fn.body[1]
assert block.handlers[0].body[0].cause.id == "exc"
assert isinstance(block.finalbody[0].targets[0].ctx, ast.Del)

match = ast.parse("""match item:
    case {"key": [Point(x, y=z), *rest], **other} if x:
        pass
    case True | None as value: return value
    case _: pass
""").body[0]
seq = match.cases[0].pattern.patterns[0]
assert seq.patterns[0].kwd_attrs == ["y"] and seq.patterns[1].name == "rest"
assert match.cases[1].pattern.pattern.patterns[1].value is None
assert match.cases[2].pattern.name is None

line = ast.parse("é: int = 1; b = c = 2 # trailing", mode="single").body
assert line[0].simple == 1 and line[1].col_offset == 13
assert len(line[1].targets) == 2
for bad in ("if x:\npass", "a =", "try: pass", "def f():", "a = (1]", "a b", "a = 1; if x: pass"):
    try:
        ast.parse(bad)
    except SyntaxError:
        pass
    else:
        raise AssertionError(bad)
assert ast.parse("if x: pass;").body[0].end_col_offset == 11
manager = ast.parse("with (cm := manager()): pass").body[0]
assert isinstance(manager.items[0].context_expr, ast.NamedExpr)
assert ast.parse("type = [1]").body[0].targets[0].id == "type"
if sys.implementation.name == "micropython" or sys.version_info >= (3, 12):
    assert ast.parse("type Pair[T] = tuple[T, T]").body[0].type_params[0].name == "T"
    formatted = ast.parse('f"{x["name"]}"').body[0].value
    assert formatted.values[0].value.slice.value == "name"
print("ok")
