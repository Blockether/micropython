"""Run with CPython and the path to the peer's Unix binary."""

import json
from pathlib import Path
import subprocess
import sys


def send(proc, **frame):
    print(json.dumps(frame), file=proc.stdin, flush=True)


def receive(proc):
    return json.loads(proc.stdout.readline())


def interrupt(proc):
    send(proc, id=1, op="hello", protocol_version=2, role="session", limits={"frame_bytes": 4096})
    assert receive(proc)["value"]["role"] == "session"
    send(
        proc,
        id=2,
        op="configure",
        revision=1,
        context={},
        tools=[dict(id="echo", path=["echo"], params=[])],
    )
    assert receive(proc)["value"] == {}
    send(
        proc,
        id=3,
        op="eval",
        revision=1,
        source=dict(
            text="""
await asyncio.sleep_ms(1)
persisted = 42
asyncio.create_task(echo())
await asyncio.sleep_ms(2)
print('ready')
while True:
    pass
"""
        ),
    )
    call = receive(proc)
    assert call["op"] == "invoke"
    assert receive(proc)["text"] == "ready\n"
    send(proc, id=call["id"], value=123)
    send(proc, id=4, op="interrupt", eval=3, reason="user")
    assert receive(proc) == dict(id=4, value="accepted")
    reply = receive(proc)["value"]
    assert reply["status"] == "interrupted" and reply["reusable"]
    send(proc, id=5, op="eval", revision=1, source=dict(text="print(persisted)"))
    assert receive(proc)["text"] == "42\n"
    assert receive(proc)["value"]["status"] == "ok"
    for ident, launch in (
        (6, "await asyncio.create_task(spin())"),
        (8, "asyncio.create_task(spin())\nawait asyncio.sleep(10)"),
        (10, "await gather(spin(), delay())"),
    ):
        send(
            proc,
            id=ident,
            op="eval",
            revision=1,
            source=dict(
                text="""
async def delay():
    await asyncio.sleep(10)

async def spin():
    await asyncio.sleep_ms(1)
    print('running')
    while True:
        pass
"""
                + launch
            ),
        )
        ready = receive(proc)
        assert ready.get("text") == "running\n", ready
        send(proc, id=ident + 1, op="interrupt", eval=ident, reason="user")
        assert receive(proc) == dict(id=ident + 1, value="accepted")
        reply = receive(proc)["value"]
        assert reply["status"] == "interrupted" and reply["reusable"]
    send(proc, id=12, op="shutdown")
    assert receive(proc)["value"] == {}


if __name__ == "__main__":
    import threading

    with subprocess.Popen(
        [sys.argv[1], str(Path(__file__).with_name("main.py"))],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        timer = threading.Timer(3, proc.kill)
        timer.start()
        try:
            interrupt(proc)
            assert proc.wait() == 0
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
