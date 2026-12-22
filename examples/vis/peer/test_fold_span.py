"""Run with the native session package. Check metadata sent by the actual binding."""

import asyncio
import sys

sys.path.append("examples/vis")
from adapter import Peer

FOLD = {
    "id": "session.fold_session",
    "path": ["session", "fold_session"],
    "params": [
        {"name": name, "required": True, "kind": "positional_or_keyword"}
        for name in ("key", "gist")
    ],
}


class Host:
    def __init__(self):
        self.queue = []
        self.calls = []
        self.outputs = []
        self.peer = Peer(self)
        self.ident = 0

    def send(self, frame):
        if frame.get("op") == "invoke":
            assert frame["tool"] == FOLD["id"]
            self.calls.append(frame)
            self.queue.append({"id": frame["id"], "value": "done"})
        elif frame.get("event") == "output":
            self.outputs.append(frame["text"])
        else:
            assert frame["id"] == self.ident
            self.reply = frame["value"]

    async def receive(self):
        while not self.queue:
            await asyncio.sleep_ms(1)
        return self.queue.pop(0)

    def send_bulk(self, ident, data):
        assert ident == self.calls[-1]["id"]
        self.data = data

    async def ask(self, op, **args):
        self.ident += 1
        await self.peer.dispatch(dict(id=self.ident, op=op, **args))

    async def block(self, source, count=1):
        self.calls = []
        self.outputs = []
        await self.ask("eval", source={"text": source}, revision=1)
        assert self.reply["status"] == "ok", self.reply
        assert len(self.calls) == count
        return "".join(self.outputs)


async def test():
    host = Host()
    await host.ask("hello", role="session", protocol_version=2, features=[], limits={})
    await host.ask("configure", revision=1, context={}, tools=[FOLD])
    for quotes, note in (("'", "Łódź"), ("'''", "Gdańsk\n# test"), ('"""', "abc;def")):
        code = (
            "print('Ż');\tprint(await session.fold_session('t1', "
            + quotes
            + note
            + quotes
            + ")); print(42)"
        )
        assert await host.block(code) == "Ż\ndone\n42\n"
        call = host.calls[0]
        assert call["args"] == {"key": "t1", "gist": note}
        start = code.encode().index(note.encode())
        assert call.get("fold_span") == {"start": start, "end": start + len(note.encode())}, call

    stmt = "await session.fold_session('t1', 'fact')"
    source = "print('fact')\r\n" + stmt + "; " + stmt
    await host.block(source, 2)
    start = source.index("fact", source.index("await"))
    for call in host.calls:
        assert call["fold_span"] == {"start": start, "end": start + 4}
        start += 2 + len(stmt)

    note = "x" * 66000
    source = "await session.fold_session('t1', '" + note + "')"
    await host.block(source)
    call = host.calls[0]
    assert "args_blob" in call and "args" not in call
    assert call["fold_span"]["end"] - call["fold_span"]["start"] == len(note)
    assert b"fold_span" not in host.data

    for value in ("note", "note + ''", "f'{note}'", "r'fact'", "'fa' 'ct'", "'fa\\x63t'"):
        await host.block("note = 'fact'\nawait session.fold_session('t1', " + value + ")")
        assert "fold_span" not in host.calls[0]

    await host.block(
        "real = session\nasync def save():\n    return await real.fold_session('t1', 'fact')\n"
        "class Other:\n    async def fold_session(self, key, note):\n        return len(note)",
        0,
    )
    await host.block("await save()")
    assert "fold_span" not in host.calls[0]
    source = "await save(); " + stmt + "; await save()"
    await host.block(source, 3)
    start = source.index("fact")
    assert "fold_span" not in host.calls[0]
    assert host.calls[1]["fold_span"] == {"start": start, "end": start + 4}
    assert "fold_span" not in host.calls[2]
    assert (
        await host.block(
            "session = Other(); print(await save()); "
            "print(await session.fold_session('t1', 'fact'))"
        )
        == "done\n4\n"
    )
    assert "fold_span" not in host.calls[0]
    await host.block("session = real", 0)
    await host.block(
        "async def nested():\n    return await session.fold_session('t1', 'fact')\nawait nested()"
    )
    assert "fold_span" not in host.calls[0]
    await host.block("await session.fold_session('t1', 'fact', fold_span=123)")
    assert "fold_span" not in host.calls[0]
    assert host.calls[0]["args"]["fold_span"] == 123
    print("fold spans ok")


asyncio.run(asyncio.wait_for(test(), 5))
