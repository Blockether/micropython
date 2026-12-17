"""Run on native MicroPython. Only the fake gateway answers process requests."""

import asyncio
import sys


class Processes:
    def _bind(self, call, call_async=None):
        self.call = call
        self.call_async = call_async


processes = Processes()
sys.modules["subprocess"] = processes
from main import NativePeer


class Host:
    def __init__(self):
        self.peer = NativePeer(self)
        self.queue = []
        self.calls = []

    def send(self, frame):
        if "op" not in frame:
            self.reply = frame
            return
        self.calls.append(frame)
        ident = frame["id"]
        if frame["op"] == "invoke_cancel":
            assert frame["call"] == self.wait
            self.queue.extend(
                [
                    dict(id=ident, value="accepted"),
                    dict(id=self.wait, error=dict(message="stopped")),
                ]
            )
        elif frame["tool"] == "session.shell_wait":
            self.wait = ident
            self.queue.append(dict(op="interrupt", id=100, eval=frame["eval"]))
        elif frame["args"].get("delay"):
            self.delayed = ident
        else:
            if frame["args"].get("flush"):
                self.queue.append(dict(id=self.delayed, value="released"))
            self.queue.append(dict(id=ident, value=frame["args"]))

    def receive_idle(self):
        return self.queue.pop(0)

    async def receive(self):
        while not self.queue:
            await asyncio.sleep_ms(1)
        return self.receive_idle()

    async def ask(self, ident, op, **args):
        await self.peer.dispatch(dict(id=ident, op=op, **args))
        assert self.reply["id"] == ident, self.reply
        return self.reply["value"]

    async def block(self, ident, text, status="ok"):
        result = await self.ask(ident, "eval", revision=self.peer.revision, source=dict(text=text))
        assert result["status"] == status and result["reusable"], result
        assert processes.call is None and not self.queue


async def test():
    host = Host()
    tools = [
        dict(id="session." + name, path=["session", name], params=[])
        for name in ("shell", "shell_wait", "shell_operation")
    ]
    await host.ask(1, "hello", role="session", protocol_version=2, limits=dict(invokes_per_eval=2))
    await host.ask(2, "configure", revision=1, context={}, tools=tools)
    await host.block(
        3,
        """
import subprocess
saved = subprocess.call
assert saved('session.shell', {'options': {}}) == {'options': {}}
""",
    )
    assert host.calls == [
        dict(id=1, op="invoke", eval=3, revision=1, tool="session.shell", args=dict(options={}))
    ]
    await host.block(4, "saved('session.shell', {})", "error")
    await host.block(5, "subprocess.call('other', {})", "error")
    assert len(host.calls) == 1
    await host.block(
        6,
        """
try:
    subprocess.call('session.shell_wait', {})
finally:
    subprocess.call('session.shell_operation', {'operation':'cancel'})
""",
        "interrupted",
    )
    assert host.calls[-2]["args"] == dict(operation="cancel")
    assert host.calls[-1]["op"] == "invoke_cancel"
    await host.block(
        7,
        """
first = asyncio.create_task(subprocess.call_async('session.shell', {'delay': True}))
await asyncio.sleep_ms(1)
assert subprocess.call('session.shell', {'flush': True}) == {'flush': True}
assert await first == 'released'
try:
    subprocess.call('session.shell', {})
except ValueError:
    pass
else:
    raise AssertionError('missing call limit')
""",
    )
    await host.block(
        8,
        """
try:
    await asyncio.to_thread(subprocess.call, 'session.shell', {})
except OSError:
    pass
else:
    raise AssertionError('worker accessed control pipe')
""",
    )
    await host.ask(9, "configure", revision=2, context={}, tools=tools[:-1])
    await host.block(10, "assert subprocess.call is None and subprocess.call_async is None")
    assert len(host.calls) == 6


asyncio.run(test())
