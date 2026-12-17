# requires: vis-profile

import ast


def reject(source, error=SyntaxError):
    try:
        ast.parse(source)
    except error:
        return
    raise AssertionError(source)


reject("if x:\n\ta\n        b", IndentationError)
reject("if x:\n    a\n   b", IndentationError)
reject("if x:\n\ta\n\tif y:\n\t\tb\n        c", IndentationError)
reject("if x:\n    a\n\tb", IndentationError)
for name in ("🍌", "a\xa0b", "\u0301x", "x\u200b", "x©", "５x"):
    reject(name + " = 1")
for value in ("0b_2", "0o89", "0x_", "1e+", "1e_1", "0b1_", "0x__f"):
    reject("x = " + value)

source = "if x:\r\n\\\r\n    名 = '''α\rβ''' + y\u0301\r"
stmt = ast.parse(source).body[0].body[0]
assert (stmt.lineno, stmt.col_offset) == (3, 4)
assert stmt.targets[0].end_col_offset == 7
assert stmt.value.left.value == "α\nβ"
assert (stmt.value.right.lineno, stmt.value.right.col_offset, stmt.end_col_offset) == (4, 8, 11)

ast.parse("if x:\n    \\\n# comment\n    a")
ast.parse("if x:\n\t\f    a\n    b")
ast.parse("if x:\n\ta = (\n  2\n )\n        # comment\n\tb")
values = ast.parse("0b_10, 0o_17, 0x_1f, 1_0.0_1e+1j", mode="eval").body.elts
assert [n.value for n in values] == [2, 15, 31, 100.1j]
ast.parse('f"{x:#08x} {n:{w}.{p}f} {y[1:]:#>10}"')
print("ok")
