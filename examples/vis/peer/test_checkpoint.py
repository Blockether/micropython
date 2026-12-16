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
    from adapter import seal

    host = Host()
    await host.start()
    assert host.codec == json.loads(sys.argv[1]), host.codec
    with open(sys.argv[2], "rb") as src:
        host.data = src.read()
    assert await host.ask(3, "restore", codec=host.codec, source=seal(host.data)) == {}
    scope = host.peer.scope
    scope["data"]["items"].append(17)
    cycle = []
    cycle.append(cycle)
    scope.update(bad=(1,), large=1 << 4096, cycle=cycle, inf=float("inf"), from_peer={"key": [True, -17]})
    result = await host.ask(5, "capture", sink=dict(max_bytes=4096))
    assert sorted(row["name"] for row in result["omissions"]) == ["bad", "cycle", "inf", "large"], result
    with open(sys.argv[3], "wb") as out:
        out.write(host.data)
    limited = Host()
    await limited.start()
    limited.peer.scope.update(large="x" * 256, small=1)
    result = await limited.ask(3, "capture", sink=dict(max_bytes=32))
    assert [row["name"] for row in result["omissions"]] == ["large"]
    assert limited.data == b'["small",1]\n'
    limited.peer.limits["metadata_bytes"] = 32
    await limited.peer.dispatch(dict(id=4, op="capture", sink=dict(max_bytes=32)))
    assert limited.reply["error"]["code"] == "blob"

    for row in (b'["x",["tuple",[]]]\n', b'["ok",0]\n', b'["__x",1]\n', b'["x",2]',
                b'["x",["dict",[["a",1],["a",2]]]]\n', b'["x",["dict",[[1,2]]]]\n',
                b'["x" 1]\n', b'["x",1e999]\n', b'["x","\xff"]\n'):
        await reject(b'["ok",1]\n' + row)
    await reject(b'{"definitions":[["math","import math"]]}\n')


async def reject(data):
    from adapter import seal

    host = Host()
    await host.start()
    host.data = data
    await host.peer.dispatch(dict(id=3, op="restore", codec=host.codec, source=seal(data)))
    assert host.reply["error"]["code"] == "codec", data
    assert "ok" not in host.peer.scope


def cross_test():
    import subprocess
    import tempfile
    from pathlib import Path

    sys.path.insert(0, sys.argv[2])
    import session_state
    from session_contract import CODEC

    state = dict(data={"items": [None, False, 1.25, 0.1, 3.14, -5, "żółw\n🦋", ["list", []]]}, big=1 << 4095)
    with tempfile.TemporaryDirectory() as work:
        src, dst = Path(work) / "src", Path(work) / "dst"
        omissions = []
        src.write_bytes(b'{"definitions":[]}\n' + b''.join(session_state.capture(
            state, set(), 4096, omissions, 4096)))
        assert not omissions
        subprocess.run([sys.argv[1], "-X", "heapsize=32m", __file__, json.dumps(CODEC), src, dst], check=True)
        state["data"]["items"].append(17)
        state["from_peer"] = {"key": [True, -17]}
        assert session_state.restore(dst.read_bytes(), set()) == (state, [])


if sys.implementation.name == "micropython":
    import asyncio
    sys.path.append("examples/vis")
    asyncio.run(exchange())
elif __name__ == "__main__":
    cross_test()
