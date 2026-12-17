# Run with the Unix port and the peer's native user module.
import asyncio
import sys

sys.path.append("examples/vis")
from adapter import Peer, seal


TOOL = {
    "id": "test.echo",
    "path": ["test_echo"],
    "params": [{"name": "name", "required": True, "kind": "positional_or_keyword"}],
}
PROBE = "print(ctx['session']['id'],ctx['filesystem'].get('lib',{}).get('path','absent'),ctx['access']['filesystem'].get('lib','absent'))"


class Host:
    def __init__(self):
        self.queue = []
        self.frames = []
        self.peer = Peer(self)

    def send(self, frame):
        self.frames.append(frame)
        op = frame.get("op")
        if op == "invoke":
            assert frame["tool"] == "test.echo" and frame["revision"] == 1
            name = frame["args"]["name"]
            if name == "slow":
                self.slow = frame["id"]
            elif name == "fast":
                self.queue.extend(
                    [dict(id=frame["id"], value="fast"), dict(id=self.slow, value="slow")]
                )
            elif name == "held":
                self.held = frame["id"]
                self.queue.append({"op": "interrupt", "id": 5, "eval": 4, "reason": "user"})
        elif op == "invoke_cancel":
            assert frame["call"] == self.held and frame["eval"] == 4
            self.queue.extend(
                [
                    dict(id=frame["id"], value="accepted"),
                    dict(id=self.held, error=dict(code="cancelled", message="stopped")),
                ]
            )

    async def receive(self):
        while not self.queue:
            await asyncio.sleep_ms(1)
        return self.queue.pop(0)

    def send_bulk(self, ident, data):
        self.data = data

    def read_bulk(self, ident, size):
        return self.data

    async def ask(self, ident, op, **args):
        await self.peer.dispatch(dict(id=ident, op=op, **args))
        reply = self.frames[-1]
        assert reply["id"] == ident, reply
        return reply["value"]

    async def start(self):
        hello = await self.ask(
            1, "hello", role="session", protocol_version=2, features=[], limits={}
        )
        self.codec = hello["codec"]
        ctx = dict(
            session=dict(id="example"),
            filesystem=dict(lib=dict(path="/lib")),
            access=dict(filesystem=dict(lib="read-only")),
        )
        assert await self.ask(2, "configure", revision=1, context=ctx, tools=[TOOL]) == {}

    async def block(self, ident, code, status="ok", revision=1):
        result = await self.ask(ident, "eval", revision=revision, source=dict(text=code))
        assert result["status"] == status, result
        assert result["reusable"] and not result["truncated"]
        assert result["last_seq"] == sum(
            1 for f in self.frames if f.get("eval") == ident and "text" in f
        )
        return "".join(f["text"] for f in self.frames if f.get("eval") == ident and "text" in f)


async def test():
    host = Host()
    await host.start()
    assert (
        await host.block(
            3, "persisted = 41\nprint(await gather(test_echo('slow'), test_echo('fast')))"
        )
        == "['slow', 'fast']\n"
    )
    await host.block(4, "persisted += 1\nawait test_echo('held')", "interrupted")
    assert dict(id=5, value="accepted") in host.frames and not host.queue
    assert await host.ask(6, "capture", sink=dict(max_bytes=4096)) == dict(omissions=[])
    fresh = Host()
    await fresh.start()
    fresh.data = host.data
    assert await fresh.ask(3, "restore", codec=host.codec, source=seal(host.data)) == {}
    assert await fresh.block(4, "print(persisted)") == "42\n"
    assert await fresh.block(5, PROBE) == "example /lib read-only\n"
    ctx = dict(session=dict(id="example"), filesystem={}, access=dict(filesystem={}))
    await fresh.ask(6, "configure", revision=2, context=ctx, tools=[])
    assert await fresh.block(7, PROBE, revision=2) == "example absent absent\n"
    await fresh.block(8, "await test_echo('held')", "error", 2)
    await fresh.block(9, "if", "error", 2)
    assert await fresh.block(10, "print(persisted)", revision=2) == "42\n"
    assert await fresh.ask(11, "shutdown") == {}
    isolated = Host()
    await isolated.start()
    for ident, suffix, status in ((3, "", "ok"), (5, "raise ValueError()", "error")):
        await isolated.block(
            ident,
            """
from asyncio import create_task
marks = []
async def child():
    try:
        await asyncio.sleep_ms(30)
        marks.append('late')
    finally:
        marks.append('closed')
async def parent():
    asyncio.get_event_loop().create_task(child())
    await asyncio.sleep(10)
create_task(parent())
await asyncio.sleep_ms(5)
"""
            + suffix,
            status,
        )
        assert (
            await isolated.block(ident + 1, "await asyncio.sleep_ms(50)\nprint(marks)")
            == "['closed']\n"
        )
    interrupted = Host()
    await interrupted.start()
    await interrupted.block(
        4,
        """
closed = []
async def background():
    try:
        await asyncio.sleep(10)
    finally:
        closed.append('closed')
asyncio.create_task(background())
await asyncio.sleep_ms(1)
await test_echo('held')
""",
        "interrupted",
    )
    assert not interrupted.queue
    assert await interrupted.block(6, "print(closed)") == "['closed']\n"
    print("peer ok")


asyncio.run(asyncio.wait_for(test(), 3))
