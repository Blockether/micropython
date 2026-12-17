"""Run standalone or compare: python3 test_declarations.py MICROPYTHON VIS_PYTHON_DIRECTORY."""

import json
import re
import sys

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


def test_builtin_reference():
    rows = recorded("def f(): return len")
    scope = {}
    _, helper = declarations.parse(rows["f"], scope, {})
    assert helper()([1]) == 1
    scope["len"] = None
    assert helper() is None
    _, local = declarations.parse("def g(len): return len", scope, {})
    assert local(3) == 3
    del scope["len"]
    assert helper() is len
    _, denied = declarations.parse("def g(): return eval", scope, {})
    try:
        denied()
    except NameError:
        pass
    else:
        raise AssertionError("unexpected builtin reference")


def test_helper():
    source = "def shift(x, n=2): # comment\n    # body\n    return (x + n) * 2"
    name, helper = declarations.parse(source, {}, {})
    assert name == "shift" and helper(3) == 10 and helper(3, n=4) == 14


SOURCE = ("from math import sqrt as root\n"
          "def norm(x, offset=2): return root(x) + offset\n"
          "answer = norm(9)")


def test_math_alias():
    rows = recorded(SOURCE)
    assert set(rows) == {"root", "norm"}, rows
    restored = {}
    for key in ("root", "norm"):
        name, restored[key] = declarations.parse(rows[key], restored, restored)
        assert name == key
    assert restored["norm"](9) == 5
    # A later rebind must not turn a restored math call into an arbitrary call.
    restored["root"] = lambda x: 42
    try:
        restored["norm"](9)
    except ValueError:
        pass
    else:
        raise AssertionError("rebound root was called")


def peer_capture():
    from adapter import Peer

    class Wire:
        def send_bulk(self, ident, data):
            self.data = bytes(data)

    peer = Peer(Wire())
    peer.limits = {}
    exec(SOURCE, peer.scope)
    declarations.record(SOURCE, peer.scope, peer.tracked)
    peer.scope["untracked"] = lambda: 0
    result = peer.capture(dict(id=1, sink=dict(max_bytes=4096)))
    print(json.dumps([peer.wire.data.decode(), [row["name"] for row in result["omissions"]]]))


def cross_test(binary, runtime):
    import ast
    import subprocess

    sys.path.insert(0, runtime)
    import session_eval
    import session_state

    scope = {}
    tracked = {}
    exec(compile(SOURCE, "<test>", "exec"), scope)
    session_eval.record(scope, tracked, ast.parse(SOURCE), SOURCE, "<test>", set())
    scope["untracked"] = lambda: 0
    omissions = []
    payload = b"".join(session_state.capture(scope, set(), 4096, omissions, 4096, tracked))
    actual, skipped = json.loads(subprocess.check_output([binary, __file__, "--capture"]))
    assert skipped == [row["name"] for row in omissions] == ["untracked"], skipped
    assert session_state.restore(actual.encode(), set()) == session_state.restore(payload, set())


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
                   "def f(x): return len(x)",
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
    test_builtin_reference()
    test_provenance()
    if sys.argv[1:] == ["--capture"]:
        peer_capture()
    else:
        if len(sys.argv) == 3:
            cross_test(*sys.argv[1:])
        test_math_alias()
