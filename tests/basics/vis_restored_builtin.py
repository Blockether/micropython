# requires: vis-profile

import sys


def f():
    return len


if sys.implementation.name == "micropython":
    here = __file__.replace("\\", "/")
    base = here.rsplit("/", 1)[0] if "/" in here else "."
    sys.path.insert(0, base + "/../../examples/vis/peer")
    import declarations

    _, f = declarations.parse("def f(): return len", {}, {})

print(f()([1]))
