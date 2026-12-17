"""Vis native entry point. The launcher must isolate this process."""

import asyncio
import gc
import json
import struct
import subprocess
import sys
import _vis
import _vis_block

# In the example tree session.py is one directory up. A package ships it
# next to this file instead.
if sys.path[0].endswith("/vis/peer"):
    sys.path.append(sys.path[0] + "/..")
from adapter import CHUNK, PROCESS_TOOLS, Peer, encode


class NativePeer(Peer):
    async def execute(self, source):
        owner = self.task

        def start(tool, args):
            _vis.check_owner()
            if owner is not self.task or not self.process_enabled:
                raise RuntimeError("Stale process call")
            if type(tool) is not str or tool not in PROCESS_TOOLS or type(args) is not dict:
                raise ValueError("Invalid process call")
            cleanup = tool == "session.shell_operation" and args.get("operation") == "cancel"
            return self.start_call(self.revision, tool, args, cleanup)

        def process(tool, args):
            slot = start(tool, args)
            # The event loop is blocked here. Dispatch unrelated replies and
            # interrupts on the same pipe until our reply arrives.
            while len(slot) == 1:
                self.poll_control()
            return self.call_result(slot)

        async def process_async(tool, args):
            slot = start(tool, args)
            await slot[0].wait()
            return self.call_result(slot)

        if self.process_enabled:
            subprocess._bind(process, process_async)
        else:
            subprocess._bind(None, None)
        try:
            await super().execute(source)
        finally:
            subprocess._bind(None, None)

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
        remaining = self.maximum
        parts = None
        while remaining > 0:
            # readline reserves the whole limit, even for a short control frame.
            part = self.reader.readline(min(256 if parts is None else 4096, remaining))
            if not part:
                raise EOFError("Missing frame")
            if part.endswith(b"\n"):
                if parts is None:
                    return json.loads(part)
                parts.append(part)
                return json.loads(b"".join(parts))
            if parts is None:
                parts = []
            parts.append(part)
            remaining -= len(part)
        raise ValueError("Frame too large")

    async def receive(self):
        while not _vis.ready(self.control_fd):
            await asyncio.sleep_ms(1)
        return self.receive_idle()

    def send_bulk(self, ident, data):
        _vis.check_owner()
        view = memoryview(data)
        for start in range(0, len(data), CHUNK):
            part = view[start : start + CHUNK]
            self.writer.write(struct.pack(">BQI", 0, ident, len(part)))
            self.writer.write(part)
        self.writer.write(struct.pack(">BQI", 0, ident, 0))

    def read_bulk(self, ident, size):
        _vis.check_owner()
        offset = 0
        data = b""
        while True:
            if self.reader.read(1) != b"\0":
                raise ValueError("Missing bulk header")
            target, length = struct.unpack(">QI", self.reader.read(12))
            if target != ident or length > min(CHUNK, size - offset):
                raise ValueError("Invalid chunk")
            if not length:
                if offset != size:
                    raise ValueError("Incomplete blob")
                return bytes(data)
            if length == size:
                data = self.reader.read(length)
                if len(data) != length:
                    raise EOFError("Incomplete blob")
            else:
                if not offset:
                    data = bytearray(size)
                    view = memoryview(data)
                if self.reader.readinto(view[offset : offset + length]) != length:
                    raise EOFError("Incomplete blob")
            offset += length


async def main():
    # Collect short-lived block data before it touches the whole reserved heap.
    # Leave room for the allocation that crosses the threshold.
    gc.threshold(2 * 1024 * 1024 - 64 * 1024)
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
