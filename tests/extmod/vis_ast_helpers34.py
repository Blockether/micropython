# requires: vis-profile

import ast


class Custom(ast.expr):
    _fields = ["value"]


node = Custom(None, lineno=1)
assert ast.dump(node, False, True) == "Custom(None, lineno=1)"
assert ast.dump(node, True, True, indent=2) == "Custom(value=None, lineno=1)"
assert ast.Load.__match_args__ == ()
assert ast.Name.__match_args__ == ("id", "ctx")


class Visitor(ast.NodeVisitor):
    def visit_Num(self, node):
        return node.n

    def visit_Str(self, node):
        return node.s

    def visit_NameConstant(self, node):
        return "singleton"


# The reference interpreter warns for these aliases on Python 3.12.
try:
    import warnings
except ImportError:
    pass
else:
    warnings.filterwarnings("ignore", category=DeprecationWarning)

visitor = Visitor()
assert visitor.visit(ast.Constant(42)) == 42
assert visitor.visit(ast.Constant("abc")) == "abc"
assert visitor.visit(ast.Constant(True)) == "singleton"
assert visitor.visit(ast.Constant(None)) == "singleton"
assert visitor.visit(ast.Constant((1, 2))) is None
constant = ast.Constant(n=2)
constant.s = "changed"
assert ast.dump(constant) == "Constant(value='changed')"
print("ok")
