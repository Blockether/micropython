"""Vis native entry point. The launcher must isolate this process."""

import asyncio
import json
import struct
import sys
import _vis
import _vis_block

# In the example tree session.py is one directory up. A package ships it
# next to this file instead.
if sys.path[0].endswith("/vis/peer"):
    sys.path.append(sys.path[0] + "/..")
from adapter import CHUNK, Peer, encode


class NativePeer(Peer):
    # Reject worker calls before they reserve output or request IDs.
    def output(self, *args, **kwargs):
        file = kwargs.get("file")
        if file is None or file is sys.stdout or file is sys.stderr:
            _vis.check_owner()
        return super().output(*args, **kwargs)

    def request(self, *args, **kwargs):
        _vis.check_owner()
        return super().request(*args, **kwargs)


class Pipes:
    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer
        self.control_fd = reader.fileno()
        self.maximum = 20 << 20

    def send(self, frame):
        _vis.check_owner()
        data = encode(frame) + b"\n"
        if len(data) > self.maximum:
            raise ValueError("Frame too large")
        self.writer.write(data)

    def receive_idle(self):
        _vis.check_owner()
        line = bytearray()
        while len(line) < self.maximum:
            part = self.reader.readline(min(4096, self.maximum - len(line)))
            if not part:
                raise EOFError("Missing frame")
            line.extend(part)
            if part.endswith(b"\n"):
                return json.loads(line)
        raise ValueError("Frame too large")

    async def receive(self):
        while not _vis.ready(self.control_fd):
            await asyncio.sleep_ms(1)
        return self.receive_idle()

    def send_bulk(self, ident, data):
        _vis.check_owner()
        for start in range(0, len(data), CHUNK):
            part = data[start:start + CHUNK]
            self.writer.write(b"\0" + struct.pack(">QI", ident, len(part)) + part)
        self.writer.write(b"\0" + struct.pack(">QI", ident, 0))

    def read_bulk(self, ident, size):
        _vis.check_owner()
        data = bytearray()
        while True:
            if self.reader.read(1) != b"\0":
                raise ValueError("Missing bulk header")
            target, length = struct.unpack(">QI", self.reader.read(12))
            if target != ident or length > min(CHUNK, size - len(data)):
                raise ValueError("Invalid chunk")
            if not length:
                return bytes(data)
            data.extend(self.reader.read(length))


async def main():
    reader, writer = _vis.control_pipes()
    wire = Pipes(open(reader, "rb"), open(writer, "wb"))
    peer = NativePeer(wire)
    while await peer.dispatch(wire.receive_idle()) is not False:
        wire.maximum = peer.limits["frame_bytes"]


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        _vis_block.abort_if_busy()
