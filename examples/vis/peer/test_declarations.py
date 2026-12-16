"""Run with the packaged interpreter or CPython."""

import json
import re

import declarations


def recorded(source):
    scope = {}
    exec(source, scope)
    tracked = {}
    declarations.record(source, scope, tracked)
    return dict(declarations.capture(scope, set(), tracked))


def test_mixed():
    rows = recorded("# source\ncount = 7\nimport math  # dependency\n"
                    "def norm(x):  # helper\n    # body\n\n    return math.sqrt(x) # result\n"
                    "answer = norm(9)\n")
    assert rows == {"math": "import math", "norm": "def norm(x):\n    return math.sqrt(x)"}, rows
    assert recorded('import re\npattern = "[a-z]"') == {"re": "import re"}
    assert len(recorded("import math\ndef norm(x): return math.sqrt(x)\ncount = 7")) == 2


def test_imports():
    for source, name, value in (("import re", "re", re), ("import re as rx", "rx", re),
                                ("from re import search as find", "find", re.search),
                                ("from json import loads", "loads", json.loads)):
        assert recorded(source) == {name: source}
        bound, actual = declarations.parse(source, {}, {})
        assert bound == name and actual is value


def test_helper():
    source = "def shift(x, n=2): # comment\n    # body\n    return (x + n) * 2"
    name, helper = declarations.parse(source, {}, {})
    assert name == "shift" and helper(3) == 10 and helper(3, n=4) == 14


def test_provenance():
    assert not recorded("def f(): return 1\nold = f\ndef f(): return 2\n"
                        "ignored = globals().update({'f': old})")
    assert not recorded("offset = 1\ndef f(x): return x + offset\nanswer = f(2)")
    assert not recorded("import math\nmath = 0")
    assert not recorded("def f(): return 1\nold = f\ndef f(): return 2\nf = old\n")
    assert not recorded("def f(): return 1\nf = 3")
    assert not recorded("def f(): return 1\nf = lambda: 2")
    assert not recorded('text = """\ndef f(): return 1\n"""\nf = 5')
    assert not recorded("@staticmethod\ndef f(): return 1")
    for source in ("import os", "from re import __dict__", "import re # comment\nprint(0)",
                   "def f(): # comment\n    return open(1)", "def f(x=print(1)): return x",
                   "def f(): return 1 # comment\n    print(0)"):
        try:
            declarations.parse(source, {}, {})
        except ValueError:
            continue
        raise AssertionError(source)


if __name__ == "__main__":
    test_mixed()
    test_imports()
    test_helper()
    test_provenance()
