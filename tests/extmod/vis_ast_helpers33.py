# requires: vis-profile

import ast

# Children are queued before walk hands the node to its caller.
original = ast.Pass()
tree = ast.Module([original], [])
nodes = ast.walk(tree)
assert next(nodes) is tree
tree.body.clear()
assert list(nodes) == [original]


class Expand(ast.NodeTransformer):
    def visit_Pass(self, node):
        return (node, ast.Break())


tree.body.append(original)
Expand().visit(tree)
assert ast.dump(tree, False) == "Module([Pass(), Break()], [])"
assert ast.dump(ast.keyword(None, ast.Constant(None)), False) == "keyword(value=Constant(None))"
assert ast.dump(ast.Name(ctx=ast.Load()), False, indent=2) == "Name(ctx=Load())"

assert ast.dump(ast.Name("x", ast.Load(), lineno=1), False, True, indent=2) == (
    "Name('x', Load(), lineno=1)"
)
assert ast.dump(tree, False, indent=2) == "Module(\n  [\n    Pass(),\n    Break()],\n  [])"

node = ast.Name("x", ast.Load(), lineno=5, end_lineno=6)
ast.copy_location(node, ast.Pass(lineno=None))
assert node.lineno == 5 and node.end_lineno is None
assert ast.fix_missing_locations(ast.Pass(lineno=None)).lineno is None


class Partial(ast.AST):
    _attributes = ("end_lineno", "label")


partial = ast.fix_missing_locations(Partial(label="keep"))
assert not hasattr(partial, "lineno")
ast.copy_location(partial, Partial(label="ignore", end_lineno=7))
ast.increment_lineno(partial, 3)
assert partial.label == "keep" and partial.end_lineno == 10

source = "π = (1 +\r\n     2)"
span = ast.Expr(lineno=1, col_offset=5, end_lineno=2, end_col_offset=7)
assert ast.get_source_segment(source, span, padded=True) == "    (1 +\r\n     2)"
print("ok")
