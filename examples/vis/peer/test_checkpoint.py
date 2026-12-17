"""Run with CPython: test_checkpoint.py MICROPYTHON VIS_PYTHON_DIRECTORY."""

import json
import sys


class Host:
    def __init__(self):
        from adapter import Peer

        self.peer = Peer(self)

    def send(self, frame):
        self.reply = frame

    def send_bulk(self, ident, data):
        self.data = data

    def read_bulk(self, ident, size):
        return self.data

    async def ask(self, ident, op, **args):
        await self.peer.dispatch(dict(id=ident, op=op, **args))
        assert "value" in self.reply, self.reply
        return self.reply["value"]

    async def start(self):
        hello = await self.ask(1, "hello", role="session", protocol_version=2, limits={})
        self.codec = hello["codec"]
        await self.ask(2, "configure", revision=1, context={}, tools=[])


async def exchange():
    from adapter import seal, restore_state

    # Both spellings occur in persisted data. Escaped backslashes are literal.
    old = b'["s","\\u0008\\u000c\\\\u0008"]\n'
    values, _ = restore_state(old, {})
    assert values["s"] == "\b\f\\u0008"
    await collisions()
    host = Host()
    await host.start()
    assert host.codec == json.loads(sys.argv[1]), host.codec
    with open(sys.argv[2], "rb") as src:
        host.data = src.read()
    assert await host.ask(3, "restore", codec=host.codec, source=seal(host.data)) == {}
    scope = host.peer.scope
    assert scope["dist"](9) == 5
    assert scope["root"](16) == 4
    await host.peer.execute(
        "import math as m\ndef twice(x): return x * 2\ndef obsolete(): return 42"
    )
    await host.peer.execute("obsolete = 7")
    scope["data"]["items"].append(17)
    cycle = []
    cycle.append(cycle)
    scope.update(
        pair=(1,), large=1 << 4096, cycle=cycle, inf=float("inf"), from_peer={"key": [True, -17]}
    )
    result = await host.ask(5, "capture", sink=dict(max_bytes=4096))
    assert sorted(row["name"] for row in result["omissions"]) == ["inf", "large"], result
    fresh = Host()
    await fresh.start()
    fresh.data = host.data
    await fresh.ask(3, "restore", codec=host.codec, source=seal(fresh.data))
    assert fresh.peer.scope["cycle"][0] is fresh.peer.scope["cycle"]
    assert fresh.peer.scope["data"] == scope["data"]
    with open(sys.argv[3], "wb") as out:
        out.write(host.data)
    await host.peer.execute("math = 0")
    result = await host.ask(6, "capture", sink=dict(max_bytes=4096))
    assert "dist" in [row["name"] for row in result["omissions"]]
    limited = Host()
    await limited.start()
    limited.peer.scope.update(large="x" * 256, small=1)
    result = await limited.ask(3, "capture", sink=dict(max_bytes=32))
    assert [row["name"] for row in result["omissions"]] == ["large"]
    assert limited.data == b'["small",1]\n'
    limited.peer.scope["small"] = 1.5
    result = await limited.ask(4, "capture", sink=dict(max_bytes=16))
    assert [row["name"] for row in result["omissions"]] == ["large"]
    assert limited.data == b'["small",1.5]\n'
    limited.peer.limits["metadata_bytes"] = 32
    await limited.peer.dispatch(dict(id=5, op="capture", sink=dict(max_bytes=32)))
    assert limited.reply["error"]["code"] == "blob"

    for row in (
        b'["x",["tuple",1]]\n',
        b'["ok",0]\n',
        b'["__x",1]\n',
        b'["x",2]',
        b'["x",["dict",[["a",1],["a",2]]]]\n',
        b'["x",["dict",[[1,2]]]]\n',
        b'["x",1e-999]\n',
        b'["x",1e309]\n',
        b'["x",1.0 2]\n',
        b'["x",1e+]\n',
        b'["x",01.2]\n',
        b'["x",1.2.3]\n',
        b'["x" 1]\n',
        b'["x",1e999]\n',
        b'["x","\xff"]\n',
    ):
        await reject(b'["ok",1]\n' + row)
    for text in (
        "import os",
        "import math; print(0)",
        "import math as other",
        "def math(x=print(1)): return x",
        "@print\ndef math(): return 1",
        "def math(): return 1\nprint(0)",
        "def math(): return open(1)",
        "def math(): return math.__dict__",
        "def math(): return 1; print(0)",
    ):
        await reject(encode_header([["math", text]]))
    row = ["math", "import math"]
    await reject(encode_header([row, row]))
    await reject(encode_header([row]) + b'["math",1]\n')
    await reject(encode_header([row] * 513))


async def collisions():
    from adapter import seal

    header = encode_header([["square", "def square(x): return x * x"]])
    data = header + b'["tool",42]\n["other",17]\n'
    for suffix in (b'["tool",2]\n', b'["square",2]\n', b'["tool" 42]\n', b""):
        host = Host()
        await host.start()
        tools = [dict(id=i, path=[name], params=[]) for i, name in enumerate(("tool", "square"))]
        await host.ask(3, "configure", revision=2, context={}, tools=tools)
        bindings = host.peer.scope.copy()
        host.data = data + suffix
        await host.peer.dispatch(
            dict(id=4, op="restore", codec=host.codec, source=seal(host.data))
        )
        if suffix:
            assert host.reply["error"]["code"] == "codec"
            assert host.peer.scope == bindings
            continue
        assert host.reply.get("value") == {}, host.reply
        for name in ("tool", "square"):
            assert host.peer.scope[name] is bindings[name]
        assert host.peer.scope["other"] == 17
        assert not (await host.ask(5, "capture", sink=dict(max_bytes=4096)))["omissions"]
        clean = Host()
        await clean.start()
        clean.data = host.data
        await clean.ask(3, "restore", codec=host.codec, source=seal(clean.data))
        assert clean.peer.scope["tool"] == 42 and clean.peer.scope["square"](3) == 9
        await host.ask(6, "configure", revision=3, context={}, tools=tools[:1])
        assert host.peer.scope["square"](3) == 9
        assert host.peer.scope["tool"] is host.peer.injected["tool"]
        await host.ask(7, "configure", revision=4, context={}, tools=[])
        assert host.peer.scope["tool"] == 42 and not host.peer.shadowed


def encode_header(rows):
    from adapter import encode

    return encode({"definitions": rows}) + b"\n"


async def reject(data):
    from adapter import seal

    host = Host()
    await host.start()
    host.data = data
    await host.peer.dispatch(dict(id=3, op="restore", codec=host.codec, source=seal(data)))
    assert host.reply["error"]["code"] == "codec", data
    assert "ok" not in host.peer.scope and "math" not in host.peer.scope


def cross_test():
    import subprocess
    import tempfile
    from pathlib import Path

    sys.path.insert(0, sys.argv[2])
    import ast
    import session_eval
    import session_state
    from session_contract import CODEC

    state = dict(
        data={"items": [None, False, 1.25, 0.1, 3.14, -5, "żółw\n🦋", ["list", []]]}, big=1 << 4095
    )
    floats = [
        1.2345678901234567,
        -0.0,
        sys.float_info.max,
        sys.float_info.min,
        5e-324,
        1e-300,
        -1.23456789e90,
        9007199254740992.0,
    ]
    state["data"]["floats"] = floats
    loop = ([],)
    loop[0].append(loop)
    state.update(loop=loop, again=loop)
    shared = {42}
    state.update(alias=state["data"]["items"], shared=(shared, shared))
    with tempfile.TemporaryDirectory() as work:
        src, dst = Path(work) / "src", Path(work) / "dst"
        omissions = []
        source = (
            "import math\nfrom math import sqrt as root\n"
            "def dist(x, y=4):\n    return math.sqrt(x) + y / 2"
        )
        tracked = {}
        exec(compile(source, "<test>", "exec"), state)
        session_eval.record(state, tracked, ast.parse(source), source, "<test>", set())
        src.write_bytes(
            b"".join(session_state.capture(state, set(), 4096, omissions, 4096, tracked))
        )
        assert not omissions
        subprocess.run(
            [sys.argv[1], "-X", "heapsize=32m", __file__, json.dumps(CODEC), src, dst], check=True
        )
        state["data"]["items"].append(17)
        state["from_peer"] = {"key": [True, -17]}
        values, declarations = session_state.restore(dst.read_bytes(), set())
        assert [x.hex() for x in values["data"]["floats"]] == [x.hex() for x in floats]
        loop = values.pop("loop")
        assert loop is values.pop("again") and loop[0][0] is loop
        cycle = values.pop("cycle")
        assert cycle[0] is cycle
        assert values.pop("alias") is values["data"]["items"]
        shared = values.pop("shared")
        assert shared[0] is shared[1] and shared[0] == {42}
        assert values.pop("pair") == (1,)
        assert values == dict(
            data=state["data"], big=state["big"], from_peer=state["from_peer"], obsolete=7
        )
        assert not session_eval.restore_definitions(values, declarations, set(), {})
        assert values["dist"](16, 6) == 7 and values["root"](9) == 3
        assert values["m"] is state["math"] and values["twice"](5) == 10


if sys.implementation.name == "micropython":
    import asyncio

    sys.path.append("examples/vis")
    asyncio.run(exchange())
elif __name__ == "__main__":
    cross_test()
