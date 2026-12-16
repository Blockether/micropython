"""Run the real SDK's greeter binding in a fresh native VM, not the portable decorator."""
import asyncio
import json
import sys

sys.path.insert(0, sys.argv[1])
from blockether.vis import _extension_bindings as bindings


def read(name):
    with open(sys.argv[2] + "/" + name) as f:
        return f.read()


package = bindings.PackageBindings(json.loads(read("vis-extension.json")))
token = bindings.current.set(package)
try:
    exec(read("extension.py"), {"__name__": "extension"})
    package.finish({})
finally:
    bindings.current.reset(token)
row = package.tools[("tool", "greet", "handler")]
assert row["contract"]["signature"] == "(name: str) -> str"
callback, = package.callbacks.values()
assert asyncio.run(callback(name="Vis")) == "Hello, Vis!"
print("SDK greeter ok")
