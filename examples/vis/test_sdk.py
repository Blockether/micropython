"""Bind unchanged packages with the real SDK in a fresh native VM."""

import asyncio
import json
import sys

sys.path.insert(0, sys.argv[1])
from blockether.vis import _extension_bindings as bindings


def read(path, name):
    with open(path + "/" + name) as f:
        return f.read()


def bind(path):
    package = bindings.PackageBindings(json.loads(read(path, "vis-extension.json")))
    token = bindings.current.set(package)
    try:
        scope = {"__name__": "extension"}
        exec(read(path, "extension.py"), scope)
        package.finish(scope["ext"]._methods)
    finally:
        bindings.current.reset(token)
    return package


package = bind(sys.argv[2])
row = package.tools[("tool", "greet", "handler")]
assert row["contract"]["signature"] == "(name: str) -> str"
assert asyncio.run(package.invoke_tool("greet", {"name": "Vis"})) == "Hello, Vis!"
print("SDK greeter ok")

if len(sys.argv) == 4:
    # These tools require host services. Test registration and argument dispatch
    # without pretending that the worker can provide a host.
    for fixture, targets in (
        ("sdk-async", ["deferred", "inner", "outer", "task"]),
        ("sdk-services", ["load", "save"]),
    ):
        package = bind(sys.argv[3] + "/" + fixture)
        assert sorted(package.tool_targets()) == targets
        assert bindings.current.get() is None
        for target in targets:
            try:
                package.invoke_tool(target, {"unknown": True})
            except TypeError as exc:
                assert "unknown parameter" in str(exc)
            else:
                raise AssertionError(target)
        print(fixture, "bindings ok")
