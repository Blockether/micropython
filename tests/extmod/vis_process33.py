# requires: vis-profile
# A supervised child emits a prompt and waits for input. No real process runs.
import asyncio
import binascii
import sys
import time

if sys.implementation.name == "cpython":
    # Exercise the same fake bridge with CPython's event loop.
    time.ticks_ms = lambda: time.monotonic_ns() // 1000000
    time.ticks_diff = lambda a, b: a - b
    asyncio.sleep_ms = lambda ms: asyncio.sleep(ms / 1000)

for prefix in ("", "../", "../../"):
    sys.path.insert(0, prefix + "examples/vis/peer")
import vis_process as sp


class Host:
    def __init__(self):
        self.sent = []
        self.done = False
        self.started = False

    def call(self, tool, args):
        if tool == "session.shell":
            self.started = True
            return dict(id="task", snapshot=dict(status="running"))
        snapshot = dict(status="running", stdout="tail", stdout_omitted_chars=1, stderr="err\n")
        if self.done:
            snapshot.update(status="finished", exit=0)
        if tool == "session.shell_wait":
            if not self.done:
                assert args["timeout"] < 1, "blocked until exit before sending stdin"
            return dict(finished=[dict(snapshot=snapshot)] if self.done else [])
        assert tool == "session.shell_operation"
        op = args["operation"]
        if op == "snapshot":
            return dict(snapshot=snapshot)
        if op == "read_bytes":
            options = args["options"]
            streams = {
                "stdout": b"\xcf\x80?\r\n" + (b"answer\xff" if self.done else b""),
                "stderr": b"err\x00\xfe\n",
            }
            data = streams[options["stream"]]
            offset = options["offset"]
            page = data[offset : offset + 3]
            end = offset + len(page)
            return dict(
                base64=binascii.b2a_base64(page).strip().decode(),
                next=end,
                eof=self.done and end == len(data),
            )
        if op == "logs":
            assert args["options"]["stream"] == "stdout"
            return "π?\r\n" + ("answer" if self.done else "")
        if op == "cancel":
            self.done = True
        else:
            assert op == "send"
            options = args["options"]
            if "data" in options:
                assert "text" not in options
                encoded = options["data"]["base64"]
                raw = b"".join(
                    binascii.a2b_base64(encoded[i : i + 1024].encode())
                    for i in range(0, len(encoded), 1024)
                )
                assert len(raw) <= 65536
                self.sent.append(raw)
            else:
                self.sent.append(options["text"])
            self.done = args["options"]["is_last"]

    async def acall(self, tool, args):
        await asyncio.sleep_ms(0)
        if tool == "session.shell_wait":
            while not self.done:
                await asyncio.sleep_ms(1)
        return self.call(tool, args)


def launch(tool, args):
    assert tool == "session.shell"
    assert args["options"]["stdin"] == {"base64": "/wA="}
    return dict(id="task", snapshot=dict(status="finished", exit=0))


sp._bind(launch)
assert sp.run(["x"], input=b"\xff\x00").returncode == 0

host = Host()
sp._bind(host.call)
p = sp.Popen(["x"], stdin=sp.PIPE)
try:
    p.stdin.write("not bytes")
except TypeError:
    assert not host.sent
else:
    raise AssertionError("binary stream accepted str")
p.stdin.write(b"\xcf")
p.stdin.write(b"\x80")
p.stdin.close()
assert b"".join(host.sent) == b"\xcf\x80"

host = Host()
sp._bind(host.call)
p = sp.Popen(["x"], stdout=sp.PIPE, stderr=sp.PIPE)
try:
    p.communicate(timeout=0)
except sp.TimeoutExpired as exc:
    assert exc.stderr == b"err\0\xfe\n"
else:
    raise AssertionError("missing timeout")
host.done = True
assert p.communicate() == (b"\xcf\x80?\r\nanswer\xff", b"err\0\xfe\n")

payload = b"\xff\0" * 32769
host = Host()
sp._bind(host.call)
p = sp.Popen(["x"], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE)
assert p.stdout.readline() == b"\xcf\x80?\r\n"
assert p.stderr.read(4) == b"err\0"
assert p.communicate(payload) == (b"answer\xff", b"\xfe\n")
assert b"".join(host.sent) == payload

host = Host()
sp._bind(host.call)
p = sp.Popen(["x"], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, text=True)
assert p.stdout.read(0) == ""
assert p.stdout.read(1) == "π"
assert p.stdout.readline() == "?\n"
assert p.stderr.readline() == "err\n"
assert p.returncode is None
p.stdin.writelines(["a", "b"])
assert p.communicate("c") == ("answer", "")
assert "".join(host.sent) == "abc"

host = Host()
sp._bind(host.call)
for kind, kwargs in (
    (sp.SubprocessError, dict(text=True, universal_newlines=False)),
    (TypeError, dict(bufsize="bad")),
    (ValueError, dict(cwd="a\0b")),
):
    try:
        sp.Popen(["x"], **kwargs)
    except kind:
        assert not host.started
    else:
        raise AssertionError(kwargs)

p = sp.Popen(["x"], stdout=sp.PIPE, stderr=sp.PIPE, text=True)
try:
    p.communicate(timeout=0)
except sp.TimeoutExpired as exc:
    assert exc.output == exc.stdout == "π?\r\n".encode() and exc.stderr == b"err\n"
else:
    raise AssertionError("missing timeout")
assert p.returncode is None
host.done = True
assert p.communicate() == ("π?\nanswer", "err\n")

host = Host()
sp._bind(host.call)
try:
    sp.run(["x"], capture_output=True, text=True, timeout=0)
except sp.TimeoutExpired as exc:
    assert exc.stdout == "π?\r\n".encode() and exc.stderr == b"err\n" and host.done
else:
    raise AssertionError("missing timeout")


async def stream():
    host = Host()
    sp._bind(None, host.acall)
    p = await sp.create_subprocess_exec("x", stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE)
    assert await p.stdout.read(0) == b""
    assert await p.stdout.read(1) == b"\xcf"
    assert await p.stdout.readline() == b"\x80?\r\n"
    assert await p.stderr.readline() == b"err\0\xfe\n"
    p.stdin.write(b"\xcf")
    p.stdin.write(b"\x80a")
    assert await p.communicate(payload) == (b"answer\xff", b"")
    assert b"".join(host.sent) == b"\xcf\x80a" + payload


asyncio.run(asyncio.wait_for(stream(), 2))
print("ok")
