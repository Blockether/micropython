# requires: vis-profile
# Static annotation inspection used by Vis _declare and _symbols.
import ast


def parse(text):
    return ast.parse(text, mode="eval").body


node = parse("'typing.Annotated[list[Forward], vis.Items]'")
assert isinstance(node, ast.Constant)
node = parse(node.value)
assert isinstance(node, ast.Subscript)
assert isinstance(node.value, ast.Attribute)
assert node.value.value.id == "typing" and node.value.attr == "Annotated"
assert isinstance(node.slice, ast.Tuple)
base, marker = node.slice.elts
assert base.value.id == "list" and base.slice.id == "Forward"
assert marker.value.id == "vis" and marker.attr == "Items"

node = parse("tuple[Row_2, ...] | None | str")
assert isinstance(node.left, ast.BinOp) and isinstance(node.op, ast.BitOr)
assert node.left.left.slice.elts[1].value is Ellipsis
assert node.left.right.value is None
assert node.right.id == "str"
values = parse(r"Literal['a,b]', 'it\'s', 42, False, True, None, '\u2603']").slice.elts
assert [n.value for n in values] == ["a,b]", "it's", 42, False, True, None, "☃"]
assert isinstance(parse("T[A,]").slice, ast.Tuple)
for text in (
    "pkg.Model",
    "Mapping[str, list[T]]",
    "A | (B | C)",
    "Callable[[A, B], C]",
    "Callable[[*_Args], _R]",
):
    assert ast.unparse(parse(text)) == text

for text in ("", "T[]", "A..B", "A |", "A[B,,C]", "'bad", "A; B", "A[B]junk"):
    try:
        parse(text)
    except SyntaxError:
        continue
    raise AssertionError(text)


called = []
try:
    parse("Annotated[list[T], called.append(1)]")
except SyntaxError:
    pass
assert not called
print("ok")
