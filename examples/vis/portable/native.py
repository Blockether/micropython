"""One isolated Unix worker. Only the gateway may select a snapshot at bind."""

import asyncio
import json
import os
import select
import sys
import _vis
from package import source_dirs, source_files
from adapter import (
    FIELDS,
    Fault,
    Worker,
    check_tools,
    decode,
    error,
    finish_sdk,
    name,
    number,
    ordered_parameters,
    register,
    same,
)


def read_file(path, maximum):
    with open(path, "rb") as file:
        data = file.read(maximum + 1)
    if len(data) > maximum:
        raise Fault("invalid-entry", "Package file too large.")
    return data.decode()


def check_path(path):
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or len(path) > 4096
        or any(ord(char) < 32 for char in path)
        or "\0" in path
        or any(p in ("", ".", "..") for p in path.split("/")[1:])
    ):
        raise Fault("invalid-entry", "Expected an absolute snapshot path.")


def snapshot(path):
    check_path(path)
    trusted = json.loads(read_file(path + "/vis-extension.json", 128 << 10))
    return read_file(path + "/extension.py", 1 << 20), trusted


def gateway(path):
    source, trusted = snapshot(path)
    return source, trusted, source_dirs(path)


def discover_sdk(source, scope, bindings, entry):
    from blockether import vis

    # Loose files declare metadata inline. Validate the portable subset before
    # supplying the selected entry to the SDK, without running the source twice.
    original = vis.Extension

    class Extension(original):
        def __init__(self, *, declaration):
            if not isinstance(declaration, dict) or "implementations" in declaration:
                raise Fault("unsupported", "Expected inline tool metadata.")
            check_tools(declaration)
            package = bindings.PackageBindings(
                dict(declaration, implementations={"python": entry})
            )
            token = bindings.current.set(package)
            try:
                super().__init__()
            finally:
                bindings.current.reset(token)

    order = bindings._ordered_parameters
    try:
        vis.Extension = Extension
        bindings._ordered_parameters = ordered_parameters
        exec(source, scope)
        ext = scope.get("ext")
        if not isinstance(ext, Extension):
            raise Fault("missing-tool", "Register the package on ext.")
        metadata = bindings.to_wire(ext._package.declaration)
        del metadata["implementations"]
        return metadata, finish_sdk(ext, ext._package, metadata, check_tools(metadata))
    finally:
        vis.Extension = original
        bindings._ordered_parameters = order


class GatewayWorker(Worker):
    # The gateway discovers in a disposable jail, then binds in a fresh one.
    discovered = None

    def discover(self, root, entry, source_dir):
        check_path(root)
        if (
            not name(entry)
            or len(entry) > 255
            or not entry.endswith(".py")
            or any(c in "/\\:#" or ord(c) < 32 or ord(c) == 127 for c in entry)
        ):
            raise Fault("invalid-entry", "Give a Python filename.")
        origin = root if source_dir is None else source_dir
        check_path(origin)
        if not any(item[:2] == (entry, 0x8000) for item in os.ilistdir(root)):
            raise Fault("invalid-entry", "Use a regular snapshot entry.")
        if origin != root:
            source_files(root, loose=True)
        modules = source_dirs(origin, loose=True)
        source = read_file(root + "/" + entry, 1 << 20)
        self.load = None
        sys.path.extend(modules)
        scope = {"__name__": "__vis_extension__", "__file__": origin + "/" + entry}
        if self.bindings is None:
            exec(source, scope)
            metadata = getattr(scope.get("ext"), "declaration", None)
        else:
            metadata, bound = discover_sdk(source, scope, self.bindings, entry)
        if (
            not isinstance(metadata, dict)
            or not name(metadata.get("description"))
            or "implementations" in metadata
            or "runtime" in metadata
        ):
            raise Fault("unsupported", "Supply tool metadata with Extension(declaration=...).")
        declaration = json.loads(json.dumps(metadata))
        if self.bindings is None:
            bound = register(scope["ext"], declaration, check_tools(declaration))
        declaration["implementations"] = {"micropython": entry}
        declaration["runtime"] = "micropython"
        return declaration, bound

    async def dispatch(self, request):
        op = request.get("op")
        if (
            not self.ready
            or self.stopped
            or self.tools is not None
            or not (op == "discover" or (op == "bind" and "origin" in request))
        ):
            result = await super().dispatch(request)
            if op == "hello":
                result["capabilities"] = ["discover"]
            return result
        fields = ("package_dir", "entry") if op == "discover" else FIELDS["bind"] + ("origin",)
        allowed = fields + ("op", "id", "source_dir")
        if op == "bind":
            allowed += ("access_requests",)
        if (
            any(k not in allowed for k in request)
            or any(k not in request for k in fields)
            or ("source_dir" in request and not isinstance(request["source_dir"], str))
            or (
                op == "bind"
                and (
                    request["origin"] != "discovered"
                    or request["prepared"] != {}
                    or request.get("access_requests", True) is not True
                )
            )
        ):
            raise Fault("unsupported", "Invalid discovery fields.")
        key = (
            request["package_dir"],
            request["entry" if op == "discover" else "implementation"],
            request.get("source_dir"),
        )
        if self.discovered is None:
            if self.load is None:
                raise Fault("unsupported", "Start a fresh worker.")
            declaration, bound = self.discover(*key)
            if op == "discover":
                if len(json.dumps({"declaration": declaration}).encode()) > 1 << 20:
                    raise Fault("unsupported", "Discovery result too large.")
                self.discovered = key, declaration, bound
                return {"declaration": declaration}
        else:
            if op != "bind":
                raise Fault("unsupported", "Discovery already complete.")
            original, declaration, bound = self.discovered
            self.discovered = None
            if original != key:
                raise Fault("discovery-changed", "Discovery source changed.")
        if not same(declaration, request["declaration"]):
            raise Fault("discovery-changed", "Discovery declaration changed.")
        self.backend = None  # Discovery does not grant host services.
        self.tools, self.invoke = bound
        return {"bound": sorted(self.tools)}


def pinned(path):
    files = snapshot(path) + (None,)

    def load(directory):
        if directory != path:
            raise Fault("invalid-entry", "Package directory mismatch.")
        return files

    return load


def receive(reader, maximum):
    line = bytearray()
    while len(line) <= maximum:
        part = reader.readline(min(4096, maximum + 1 - len(line)))
        if not part:
            if not line:
                return None
            raise EOFError("Partial frame")
        if part.endswith(b"\n"):
            line.extend(part[:-1])
            return decode(line, maximum)
        line.extend(part)
    raise ValueError("Oversize frame")


def send(writer, line):
    data = line.encode() + b"\n"
    if writer.write(data) != len(data):
        raise OSError("Short control write")


class Exchange:
    """Route host replies while synchronous services or the main loop own the pipes."""

    def __init__(self, reader, writer, worker):
        self.reader = reader
        self.writer = writer
        self.worker = worker
        self.seq = 0
        self.pending = {}

    def start(self, call, service, payload):
        worker = self.worker
        self.seq += 1
        line = json.dumps(
            dict(id=self.seq, op="host_call", call=call, service=service, payload=payload)
        )
        if len(line.encode()) > worker.maximum:
            raise Fault("frame-limit", "Host call exceeds the frame limit.")
        send(self.writer, line)
        return self.seq

    async def tool(self, call, payload):
        # Yield the pipes to the main loop so the host can dispatch a nested call.
        ident = self.start(call, "tool-call", payload)
        event = asyncio.Event()
        self.pending[ident] = [event, None]
        try:
            await event.wait()
            return self.result(self.pending[ident][1])
        finally:
            del self.pending[ident]

    def deliver(self, frame):
        slot = self.pending.get(frame["id"])
        if slot is not None and slot[1] is None:
            slot[1] = frame
            slot[0].set()

    def result(self, frame):
        if len(frame) == 2:
            if "value" in frame:
                return frame["value"]
            failure = frame.get("error")
            if (
                isinstance(failure, dict)
                and name(failure.get("code"))
                and isinstance(failure.get("message"), str)
            ):
                raise Fault(failure["code"], failure["message"])
        raise Fault("protocol-mismatch", "Expected the matching host service reply.")

    def __call__(self, call, service, payload):
        worker = self.worker
        self.start(call, service, payload)
        while True:
            frame = receive(self.reader, worker.maximum)
            if frame is None:
                worker.stopped = True
                raise EOFError("Host closed the connection.")
            ident = frame["id"]
            if "op" not in frame:
                # A cancelled service may finish while another call is waiting.
                if ident < self.seq:
                    self.deliver(frame)
                    continue
                if ident != self.seq:
                    break
                return self.result(frame)
            target = frame.get("call")
            if frame["op"] == "cancel" and len(frame) == 3 and (name(target) or number(target)):
                send(self.writer, worker.encode(ident, {"value": None}))
                if target == call:
                    raise asyncio.CancelledError
                if target in worker.active:
                    worker.active[target].cancel()
            elif frame["op"] == "stop" and len(frame) == 2:
                worker.stopped = True
                send(self.writer, worker.encode(ident, {"value": None}))
                raise asyncio.CancelledError
            else:
                send(self.writer, worker.encode(ident, error("busy", "Waiting for a host reply.")))
        raise Fault("protocol-mismatch", "Expected the matching host service reply.")


async def invoke(worker, writer, request):
    try:
        try:
            if worker.backend is None:
                reply = await worker.respond(request)
            else:
                reply = await worker.backend.respond(worker, request)
        except asyncio.CancelledError:
            reply = worker.encode(request["id"], error("cancelled", "Tool call cancelled."))
        send(writer, reply)
    finally:
        del worker.active[request["call"]]


async def main():
    incoming, outgoing = _vis.control_pipes()
    reader, writer = open(incoming, "rb"), open(outgoing, "wb")
    poll = select.poll()
    poll.register(incoming, select.POLLIN)
    # Never resolve guest dependencies from a user or system module tree.
    worker_dir = sys.path[0]
    sys.path[:] = [worker_dir, ".frozen"]
    bindings = None
    if len(sys.argv) == 4 and sys.argv[2] == "--sdk" and sys.argv[3].startswith("/"):
        check_path(sys.argv[3])
        sys.path[:] = [sys.argv[3], ".frozen"]
        from blockether.vis import _extension_bindings as bindings

        sys.path.append(worker_dir)
    elif len(sys.argv) != 2:
        raise ValueError("Expected DIRECTORY|--gateway [--sdk /absolute/sdk/src]")
    if sys.argv[1] == "--gateway":
        worker = GatewayWorker(gateway, bindings)
    else:
        worker = Worker(pinned(sys.argv[1]), bindings)
    if bindings is not None:
        from services import Backend

        exchange = Exchange(reader, writer, worker)
        worker.backend = Backend(exchange)
    while not worker.stopped:
        if worker.active and not poll.poll(0):
            await asyncio.sleep_ms(1)
            continue
        request = receive(reader, worker.maximum)
        if request is None:
            return
        if bindings is not None and "op" not in request:
            if request["id"] > exchange.seq:
                raise ValueError("Unknown host reply")
            exchange.deliver(request)
            continue
        call = request.get("call")
        if (
            worker.tools is not None
            and request.get("op") == "call"
            and (name(call) or number(call))
        ):
            if call in worker.active or len(worker.active) >= 64:
                send(writer, worker.encode(request["id"], error("busy", "Call not available.")))
                continue
            worker.active[call] = asyncio.create_task(invoke(worker, writer, request))
            # Start the handler before a pipelined cancellation can arrive.
            await asyncio.sleep_ms(0)
        else:
            send(writer, await worker.respond(request))


asyncio.run(main())
