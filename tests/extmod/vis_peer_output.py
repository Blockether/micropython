# requires: vis-profile
# Native Vis peer: compare captured text with CPython's text streams.
import asyncio
import builtins
import io
import sys

code = """
import builtins, io, sys
class Bad:
    def __str__(self):
        raise ValueError
try:
    print('prefix', Bad(), sep=':')
except ValueError:
    pass
builtins.print(1, 2, sep=None, end=None)
assert sys.stdout.write('ś') == 1
f = io.StringIO()
print('custom', file=f, flush=True)
print(f.getvalue(), end='')
sys.stderr.write('err')
"""


class Wire:
    def __init__(self):
        self.frames = []

    def send(self, frame):
        self.frames.append(frame)

    async def receive(self):
        await asyncio.sleep(10)

    def text(self, stream):
        return "".join(f["text"] for f in self.frames if f["stream"] == stream)


stdout, stderr, original = sys.stdout, sys.stderr, builtins.print
if sys.implementation.name == "micropython":
    try:
        from adapter import Peer
    except ImportError:
        print("SKIP")
        raise SystemExit
    wire = Wire()
    peer = Peer(wire)
    peer.limits = {}
    peer.configure(dict(revision=1, context={}, tools=[]))
    result = asyncio.run(peer.evaluate(dict(id=1, source=dict(text=code))))
    assert result["status"] == "ok", result
    assert sys.stdout is stdout and sys.stderr is stderr and builtins.print is original
    print(repr(wire.text("stdout")), repr(wire.text("stderr")))
else:
    sys.stdout = out = io.StringIO()
    sys.stderr = err = io.StringIO()
    try:
        exec(code, {})
    finally:
        sys.stdout, sys.stderr = stdout, stderr
    print(repr(out.getvalue()), repr(err.getvalue()))
