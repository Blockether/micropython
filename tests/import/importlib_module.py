# requires: vis-profile

try:
    from importlib import import_module
except ImportError:
    print("SKIP")
    raise SystemExit

assert import_module("__future__").annotations
mod = import_module("pkg.mod")
assert mod.foo() == 42
assert import_module("pkg").mod is mod
assert import_module(".mod", package="pkg") is mod
assert import_module("..mod", "pkg.child") is mod
assert import_module(".", "pkg") is import_module("pkg")
assert import_module("..", "pkg.child") is import_module("pkg")
assert import_module("sys", "ignored").__name__ == "sys"

for name, package, error in (
    ("", None, ValueError),
    (".mod", None, TypeError),
    (".mod", 42, TypeError),
    ("..mod", "pkg", ImportError),
    (".no_such_module", "pkg", ImportError),
):
    try:
        import_module(name, package)
    except error:
        pass
    else:
        raise AssertionError(name)
print("ok")
