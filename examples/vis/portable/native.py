"""One isolated Unix worker. Only the gateway may select a snapshot at bind."""

import asyncio
import json
import select
import sys
import _vis
from package import source_files
from adapter import Fault, Worker, decode, error, name, number


def read_file(path, maximum):
    with open(path, "rb") as file:
        data = file.read(maximum + 1)
    if len(data) > maximum:
        raise Fault("invalid-entry", "Package file too large.")
    return data.decode()


def snapshot(path):
    if (not isinstance(path, str) or not path.startswith("/") or len(path) > 4096
            or any(ord(char) < 32 for char in path)
            or "\0" in path or any(p in ("", ".", "..") for p in path.split("/")[1:])):
        raise Fault("invalid-entry", "Expected an absolute snapshot path.")
    trusted = json.loads(read_file(path + "/vis-extension.json", 128 << 10))
    return read_file(path + "/extension.py", 1 << 20), trusted


def gateway(path):
    source, trusted = snapshot(path)
    return source, trusted, path + "/src" if source_files(path) else None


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


async def invoke(worker, writer, request):
    try:
        try:
            reply = await worker.respond(request)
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
    sys.path[:] = [sys.path[0], ".frozen"]
    bindings = None
    if len(sys.argv) == 4 and sys.argv[2] == "--sdk" and sys.argv[3].startswith("/"):
        sys.path.insert(0, sys.argv[3])
        from blockether.vis import _extension_bindings as bindings
    elif len(sys.argv) != 2:
        raise ValueError("Expected DIRECTORY|--gateway [--sdk /absolute/sdk/src]")
    worker = Worker(gateway if sys.argv[1] == "--gateway" else pinned(sys.argv[1]), bindings)
    while not worker.stopped:
        if worker.active and not poll.poll(0):
            await asyncio.sleep_ms(1)
            continue
        request = receive(reader, worker.maximum)
        if request is None:
            return
        call = request.get("call")
        if (worker.tools is not None and request.get("op") == "call"
                and (name(call) or number(call))):
            if call in worker.active or len(worker.active) >= 64:
                send(writer, worker.encode(request["id"], error("busy", "Call not available.")))
                continue
            worker.active[call] = asyncio.create_task(invoke(worker, writer, request))
            # Start the handler before a pipelined cancellation can arrive.
            await asyncio.sleep_ms(0)
        else:
            send(writer, await worker.respond(request))


asyncio.run(main())
