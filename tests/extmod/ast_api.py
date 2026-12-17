# requires: vis-profile

import ast


source = "x = (a + b) * c"
tree = ast.parse(source)
assert ast.unparse(tree) == source
assert isinstance(tree, ast.mod) and isinstance(tree.body[0], ast.stmt)
assert [n.id for n in ast.walk(tree) if isinstance(n, ast.Name)] == ["x", "c", "a", "b"]
assert ast.get_source_segment(source, tree.body[0].value.left) == "a + b"
assert ast.dump(tree.body[0].targets[0]) == "Name(id='x', ctx=Store())"
assert ast.dump(ast.parse(b"42", mode="eval"), False) == "Expression(Constant(42))"
assert isinstance(ast.parse("pass", mode="single"), ast.Interactive)
assert isinstance(ast.parse("(int, str) -> bool", mode="func_type"), ast.FunctionType)
assert ast.get_docstring(ast.parse('"""Text\n    body"""')) == "Text\nbody"
expected = "Expression(\n  body=Constant(value=None))"
assert ast.dump(ast.parse("None", mode="eval"), indent=2) == expected
assert ast.literal_eval("{'key': [1, -2, None]}") == {"key": [1, -2, None]}
try:
    ast.literal_eval("danger()")
except ValueError:
    pass
else:
    raise AssertionError


class Replace(ast.NodeTransformer):
    def visit_Name(self, node):
        if node.id == "b":
            return ast.copy_location(ast.Constant(3), node)
        return node


Replace().visit(tree)
assert ast.unparse(tree) == "x = (a + 3) * c"
assert ast.increment_lineno(tree, 2).body[0].value.left.right.lineno == 3
node = ast.fix_missing_locations(ast.Expr(value=ast.Constant(1)))
assert node.value.lineno == 1 and node.value.col_offset == 0
name = ast.Name("x", ast.Load(), lineno=1, col_offset=5, end_lineno=1, end_col_offset=6)
assert ast.get_source_segment("π + x", name) == "x"
print("ok")
