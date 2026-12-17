# requires: vis-profile

import ast


def rejects(source, version):
    try:
        ast.parse(source, feature_version=version, type_comments=True)
    except SyntaxError:
        return
    raise AssertionError((source, version))


source = (
    "# type: ignore[first]\r\n"
    'x = f"{1 # type: ignore[field]\n}" # type: ignore[last]\n'
    'y = f"{\n # type: ignore[alone]\n 2}"\n'
    "z = 3 \\\n # type: ignore[joined]\n"
    "s = f\"{'# type: ignore'}\"\n"
    't = """# type: ignore\n# type: ignore"""\n'
)
assert [(i.lineno, i.tag) for i in ast.parse(source, type_comments=True).type_ignores] == [
    (1, "[first]\n"),
    (2, "[field]"),
    (3, "[last]"),
    (5, "[alone]\n"),
    (8, "[joined]"),
]
rejects('x = f"{1 # type: int\n}"', 12)

source = """async = 'async await' # type: str
def await(async):
    global await
    return async.await(async=await)
async def task():
    if ready:
        await work()
await = async
"""
for version in (5, (3, 6)):
    first, fn, task, last = ast.parse(source, feature_version=version, type_comments=True).body
    assert first.value.value == "async await" and first.type_comment == "str"
    assert first.targets[0].id == "async" and first.targets[0].end_col_offset == 5
    assert fn.name == "await" and fn.args.args[0].arg == "async"
    assert fn.body[0].names == ["await"]
    call = fn.body[1].value
    assert call.func.attr == "await" and call.keywords[0].arg == "async"
    assert isinstance(task.body[0].body[0].value, ast.Await)
    assert last.targets[0].id == "await" and last.value.id == "async"
assert isinstance(ast.parse("await(x)", mode="eval", feature_version=4).body, ast.Call)
assert isinstance(ast.parse("await(x)", mode="eval", feature_version=7).body, ast.Await)
assert (
    ast.parse("import async.await as async", feature_version=6).body[0].names[0].name
    == "async.await"
)
expr = ast.parse('async, f"{await(1)} {_0000}"', mode="eval", feature_version=6).body
parts = expr.elts[1].values
assert parts[0].value.func.id == "await" and parts[-1].value.id == "_0000"
assert ast.parse("# note\\\n# type: ignore", type_comments=True).type_ignores[0].tag == "\n"
rejects(source, 7)
rejects("async def f(): await = 2", 6)
rejects("async def f(): pass", 4)
rejects("async = 1_000", 5)
print("ok")
