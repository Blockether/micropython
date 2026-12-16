"""WebAssembly host hooks for the shared Vis session peer."""

import asyncio
import asyncio.core as core
import json
import sys
import vis_host

sys.modules["_vis"] = sys.modules["_vis_block"] = sys.modules[__name__]
import adapter
import declarations


class Wire:
    def __init__(self):
        self.queue = asyncio.Queue()
        self.bulk = {}

    def send(self, frame):
        vis_host.send(adapter.encode(frame).decode())

    def receive(self):
        return self.queue.get()

    def send_bulk(self, ident, data):
        vis_host.bulk(ident, bytes(data).decode())

    def read_bulk(self, ident, size):
        data = self.bulk.pop(ident, None)
        if data is None or len(data) != size:
            raise ValueError("Invalid bulk size")
        return data

    def decode(self, text, bulk):
        frame = json.loads(text)
        if bulk is not None:
            self.bulk[frame["id"]] = bulk.encode()
        return frame


class WasmPeer(adapter.Peer):
    async def execute(self, source):
        if isinstance(self.code, Exception):
            raise self.code
        result = exec(self.code, self.scope)
        if result is not None:
            await result
        declarations.record(source, self.scope, self.tracked)


wire = Wire()
peer = WasmPeer(wire)
# STORE_NAME after a suspended module uses the VM's current locals.
peer.scope = __import__("__main__").__dict__
peer.injected = {"__name__": peer.scope["__name__"]}


def prepare():
    global frame
    frame = wire.decode(vis_host.frame, vis_host.bulkText)
    if frame["op"] == "eval":
        source = frame["source"]
        text = wire.bulk[frame["id"]].decode() if "blob" in source else source["text"]
        try:
            peer.code = compile(text, "<block>", "exec")
        except Exception as error:
            peer.code = error


def enqueue(text, bulk):
    wire.queue.put_nowait(wire.decode(text, bulk))


async def dispatch():
    global frame
    try:
        await peer.dispatch(frame)
        # An interrupt can race the reader's cancellation at the end of eval.
        while not wire.queue.empty():
            await peer.dispatch(wire.queue.get_nowait())
    finally:
        peer.code = frame = None
        wire.bulk.clear()


# WebAssembly workers are owned by their awaiting task. Cancellation runs
# _to_thread's finally clause, closing its Worker before the next block.
_create = core.create_task
_children = set()


def _track(coro):
    # The WASM scheduler lacks the Unix task completion hook. Release old
    # results before the next allocation, including tasks cancelled at start.
    for child in list(_children):
        if child.done():
            _children.remove(child)
    task = _create(coro)
    _children.add(task)
    return task


def watch(fd, scope, poll):
    # The JS event loop delivers control frames via enqueue, not a native fd.
    create = _track if scope is not None else _create
    asyncio.create_task = core.create_task = create


def threads_active():
    for task in list(_children):
        if task.done():
            _children.remove(task)
        else:
            task.cancel()
    return bool(_children)
