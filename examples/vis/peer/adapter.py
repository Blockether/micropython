"""Experimental Vis session peer. Trusted blocks and one interpreter per peer."""

import asyncio
import asyncio.core as core
import binascii
import hashlib
import json
import math
import sys
import _vis
import _vis_block
import session
import declarations

CODEC = {"id": "vis-python-data", "version": 1}
CHUNK = 65536


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


def seal(data):
    digest = binascii.hexlify(hashlib.sha256(data).digest()).decode()
    return {"bytes": len(data), "sha256": digest}


def check_json(value, depth=32):
    if depth < 0:
        raise ValueError("Too deeply nested")
    if type(value) is dict:
        for k, v in value.items():
            if type(k) is not str:
                raise TypeError("Non-string key")
            check_json(v, depth - 1)
    elif type(value) is list:
        for item in value:
            check_json(item, depth - 1)
    elif type(value) is float:
        if not math.isfinite(value):
            raise ValueError("Non-finite float")
    elif value is not None and type(value) not in (str, bool, int):
        raise TypeError("Not JSON data")


# Data records use the Python session codec.
INT_LIMIT = 1 << 4096


def state_name(name):
    if type(name) is not str or not name or len(name.encode()) > 1024 or name.startswith("__"):
        return False
    # The peer has no Unicode identifier tables.
    return not "0" <= name[0] <= "9" and all(
        c == "_" or "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9" for c in name
    )


def state_float(value):
    if not math.isfinite(value):
        raise ValueError("Non-finite float")
    if not value:
        return
    # The two engines do not always round decimal floats the same way.
    # Accept only decimals strictly within half an ulp of this binary64.
    text = str(abs(value)).split("e")
    exponent = int(text[1]) if len(text) > 1 else 0
    digits = text[0].split(".")
    if len(digits) > 1:
        exponent -= len(digits[1])
    numerator = int("".join(digits)) * 10 ** max(exponent, 0)
    denominator = 10 ** max(-exponent, 0)
    fraction, power = math.frexp(abs(value))
    mantissa = int(fraction * (1 << 53))
    numerator <<= max(53 - power, 0)
    denominator <<= max(power - 53, 0)
    delta = numerator - mantissa * denominator
    scale = 4 if delta < 0 and mantissa == 1 << 52 else 2
    if abs(delta) * scale >= denominator or float(str(value)) != value:
        raise ValueError("Inexact checkpoint float")


def state_value(value, nodes, reading, depth=0):
    nodes[0] -= 1
    if nodes[0] < 0 or depth > 24:
        raise ValueError("State value is too complex")
    kind = type(value)
    if value is None or kind is bool:
        return value
    if kind is str:
        value.encode().decode("utf-8", "strict")
        return value
    if kind is int and -INT_LIMIT < value < INT_LIMIT:
        return value
    if kind is float:
        state_float(value)
        return value
    if reading:
        if kind is not list or len(value) != 2 or type(value[1]) is not list:
            raise ValueError("Invalid state collection")
        tag, items = value
        if tag == "list":
            return [state_value(item, nodes, True, depth + 1) for item in items]
        if tag == "dict":
            result = {}
            for pair in items:
                if type(pair) is not list or len(pair) != 2 or type(pair[0]) is not str:
                    raise ValueError("Invalid state pair")
                key = state_value(pair[0], nodes, True, depth + 1)
                if key in result:
                    raise ValueError("Duplicate state key")
                result[key] = state_value(pair[1], nodes, True, depth + 1)
            return result
    elif kind is list:
        return ["list", [state_value(item, nodes, False, depth + 1) for item in value]]
    elif kind is dict:
        pairs = []
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("Non-string key")
            pairs.append([state_value(key, nodes, False, depth + 1),
                          state_value(item, nodes, False, depth + 1)])
        return ["dict", pairs]
    raise ValueError("Unsupported checkpoint value")


def restore_state(data, scope):
    result = {}
    tracked = {}
    nodes = [1000000]
    start = 0
    while start < len(data):
        end = data.find(b"\n", start)
        if end < 0:
            raise ValueError("Incomplete state entry")
        line = data[start:end]
        entry = json.loads(line.decode("utf-8", "strict"))
        if not start and type(entry) is dict:
            rows = entry.get("definitions")
            if (len(entry) != 1 or type(rows) is not list or len(rows) > declarations.TRACKED
                    or encode(entry) != line):
                raise ValueError("Invalid state header")
            segments = {}
            for row in rows:
                if type(row) is not list or len(row) != 2:
                    raise ValueError("Invalid definition")
                name, segment = row
                if (not state_name(name) or name in scope or name in segments
                        or type(segment) is not str):
                    raise ValueError("Invalid or conflicting definition")
                segments[name] = segment
            # Resolve math imports before helpers regardless of declaration order.
            for name in sorted(segments, key=lambda key: segments[key].startswith("def")):
                segment = segments[name]
                bound, value = declarations.parse(segment, scope, result)
                if name != bound:
                    raise ValueError("Mismatched definition")
                tracked[name] = (segment, value)
                result[name] = value
            start = end + 1
            continue
        if type(entry) is not list or len(entry) != 2:
            raise ValueError("Expected state entry")
        name, value = entry
        if not state_name(name) or name in scope or name in result:
            raise ValueError("Invalid or conflicting state name")
        result[name] = state_value(value, nodes, True)
        # MicroPython's parser accepts missing separators. Require compact
        # records and refuse numbers whose spelling changed on import.
        if encode(entry) != line:
            raise ValueError("Non-canonical state entry")
        start = end + 1
    return result, tracked


# The session owns this loop. Keep the factory stable across blocks: guest
# code can save an alias, and gather and Loop use the core entry point.
_create_task = core.create_task
_children = None


def create_task(coro):
    task = _create_task(coro)
    if _children is not None:
        _children.append(task)
    return task


asyncio.create_task = core.create_task = create_task


async def drain(children):
    # A finally clause can spawn more work or suppress cancellation. Never
    # return a reusable worker if cleanup does not converge.
    for _ in range(32):
        children[:] = [task for task in children if not task.done()]
        if not children and not _vis_block.threads_active():
            return
        for task in children:
            task.cancel()
        await asyncio.sleep_ms(1)
    raise SystemExit("Guest tasks refused cancellation")


class Peer:
    def __init__(self, wire):
        self.wire = wire
        self.scope = {}
        self.tracked = {}
        self.injected = {}
        self.limits = None
        self.revision = self.sent = self.active = 0
        self.fresh = True
        self.pending = {}

    def reply(self, ident, value):
        self.wire.send({"id": ident, "value": value})

    def reject(self, ident, code, message):
        self.wire.send({"id": ident, "error": {"code": code, "message": message}})

    def configure(self, frame):
        revision = frame["revision"]
        tools = {}
        for tool in frame["tools"]:
            name = ".".join(tool["path"])
            if name in tools:
                raise ValueError("Duplicate binding")
            params = [p["name"] for p in tool["params"]
                      if p["kind"] in ("positional_only", "positional_or_keyword")]
            tools[name] = (tool["id"], params)
        bindings = dict(__name__="__vis_session__", print=self.output, asyncio=asyncio, json=json)
        session.bind(bindings, frame["context"], tools, revision, self.invoke)
        for key in bindings:
            if key in self.scope and key not in self.injected:
                raise ValueError("Binding collision: " + key)
        for key, old in self.injected.items():
            if self.scope.get(key) is old:
                self.scope.pop(key, None)
        self.scope.update(bindings)
        self.injected = bindings
        self.revision = revision

    def output(self, *args, sep=" ", end="\n", file=None, flush=False):
        if file is not None and file is not sys.stdout and file is not sys.stderr:
            return print(*args, sep=sep, end=end, file=file)
        stream = "stderr" if file is sys.stderr else "stdout"
        text = sep.join(str(arg) for arg in args) + end
        while self.active and text and self.seq < self.limits.get("output_events", 2048):
            size = min(self.remaining, self.limits.get("output_event_bytes", 16384))
            chunk = text[:size]
            while len(chunk.encode()) > size:
                chunk = chunk[:len(chunk) // 2]
            if not chunk:
                break
            self.seq += 1
            self.remaining -= len(chunk.encode())
            self.wire.send(dict(event="output", eval=self.active, seq=self.seq, stream=stream, text=chunk))
            text = text[len(chunk):]
        if text:
            self.truncated = True

    def request(self, op, slot, **fields):
        self.sent += 1
        self.pending[self.sent] = slot
        self.wire.send(dict(id=self.sent, op=op, eval=self.active, **fields))
        return self.sent

    async def invoke(self, revision, tool, args):
        if revision != self.revision or not self.active or self.interrupted or self.task.done():
            raise RuntimeError("Stale tool call")
        if len(self.pending) >= self.limits.get("pending_invokes", 16) or not self.calls_left:
            raise ValueError("Too many calls")
        check_json(args)
        data = encode(args)
        if len(data) > self.limits.get("args_bytes", 1 << 20):
            raise ValueError("Arguments too large")
        self.calls_left -= 1
        ready = asyncio.Event()
        slot = [ready]
        if len(data) > CHUNK or len(data) + 512 > self.limits.get("frame_bytes", 2 << 20):
            ident = self.request("invoke", slot, revision=revision, tool=tool, args_blob=seal(data))
            self.wire.send_bulk(ident, data)
        else:
            self.request("invoke", slot, revision=revision, tool=tool, args=args)
        await ready.wait()
        reply = slot[1]
        if "error" in reply:
            raise RuntimeError(reply["error"]["message"])
        return reply["value"]

    def blob(self, ident, expected, limit):
        if not 0 <= expected["bytes"] <= limit:
            raise ValueError("Invalid blob size")
        data = self.wire.read_bulk(ident, expected["bytes"])
        if seal(data) != expected:
            raise ValueError("Invalid blob seal")
        return data

    def handle(self, frame):
        ident = frame["id"]
        if frame.get("op") == "interrupt":
            current = asyncio.current_task()
            running = current is not self.reader
            accepted = frame["eval"] == self.active and (running or not self.task.done())
            self.reply(ident, "accepted" if accepted else "already_done")
            if accepted:
                self.interrupted = True
                # Task.cancel forwards down the direct await chain. Never
                # cancel the running leaf twice: we raise into it below.
                leaf = self.task
                while isinstance(leaf.data, core.Task):
                    leaf = leaf.data
                if current is not leaf:
                    self.task.cancel()
                if running:
                    raise asyncio.CancelledError()
        elif "op" in frame:
            self.reject(ident, "state", "Busy")
        else:
            slot = self.pending.pop(ident)
            if slot is not None:
                if "value_blob" in frame:
                    data = self.blob(ident, frame["value_blob"], self.limits["tool_result_bytes"])
                    frame["value"] = json.loads(data)
                slot.append(frame)
                slot[0].set()

    def poll_control(self):
        # A concurrent tool reply may precede the interrupt on the same pipe.
        self.handle(self.wire.receive_idle())

    async def pump(self):
        while True:
            self.handle(await self.wire.receive())
            await asyncio.sleep_ms(0)

    async def execute(self, source):
        block = _vis_block.compile(source, self.scope)
        prev = _vis_block.swap_locals(self.scope)
        try:
            result = block()
            if result is not None:
                await result
        finally:
            _vis_block.swap_locals(prev)
        declarations.record(source, self.scope, self.tracked)

    async def evaluate(self, frame):
        global _children
        source = frame["source"]
        if "blob" in source:
            data = self.blob(frame["id"], source["blob"], self.limits["source_bytes"])
            text = data.decode()
        else:
            text = source["text"]
        self.active = frame["id"]
        self.fresh = self.interrupted = False
        self.seq = 0
        self.truncated = False
        self.calls_left = self.limits.get("invokes_per_eval", 4096)
        self.remaining = self.limits.get("output_bytes", 8 << 20)
        self.task = _create_task(self.execute(text))
        self.reader = _create_task(self.pump())
        _children = []
        _vis.watch(getattr(self.wire, "control_fd", -1), self.scope, self.poll_control)
        try:
            await self.task
            result = dict(status="ok")
        except asyncio.CancelledError:
            result = dict(status="interrupted")
        except Exception as error:
            code = "syntax" if isinstance(error, SyntaxError) else "python"
            fault = dict(code=code, message=type(error).__name__ + ": " + str(error))
            result = dict(status="error", fault=fault)
        finally:
            try:
                await drain(_children)
            finally:
                _vis.watch(-1, None, None)
                _children = None
            reader = self.reader
            for call in list(self.pending):
                self.request("invoke_cancel", None, call=call)
            while self.pending and not reader.done():
                await asyncio.sleep_ms(1)
            reader.cancel()
            self.active = 0
            try:
                await reader
            except asyncio.CancelledError:
                pass
            self.task = self.reader = None
        return dict(status="interrupted") if self.interrupted else result

    def capture(self, frame):
        data = bytearray()
        omissions = []
        metadata = 24
        nodes = [1000000]
        maximum = frame["sink"]["max_bytes"]
        rows = list(declarations.capture(self.scope, self.injected, self.tracked))
        if rows:
            header = encode(dict(definitions=rows)) + b"\n"
            if len(header) > maximum:
                raise ValueError("State definitions exceed the capture limit")
            data.extend(header)
        declared = {row[0] for row in rows}
        for name, value in self.scope.items():
            if name in self.injected or name in declared or type(name) is str and name.startswith("__"):
                continue
            valid = state_name(name)
            try:
                if not valid:
                    raise ValueError("Invalid state name")
                row = encode([name, state_value(value, nodes, False)]) + b"\n"
                if len(data) + len(row) > maximum:
                    raise ValueError("State value exceeds the capture limit")
                data.extend(row)
            except (TypeError, ValueError, OverflowError) as error:
                omission = dict(name=name if valid else "<invalid>", reason=str(error))
                metadata += len(encode(omission)) + 1
                if metadata > self.limits.get("metadata_bytes", 1 << 20):
                    raise ValueError("State omissions exceed the metadata limit")
                omissions.append(omission)
        self.wire.send_bulk(frame["id"], data)
        return dict(omissions=omissions)

    async def dispatch(self, frame):
        ident, op = frame["id"], frame["op"]
        value = {}
        if self.limits is None:
            if op != "hello" or frame["protocol_version"] != 2 or frame["role"] != "session":
                raise ValueError("Expected session hello")
            self.limits = frame["limits"].copy()
            value = dict(protocol_version=2, role="session", features=[], limits=self.limits, codec=CODEC)
        elif op == "shutdown":
            self.reply(ident, {})
            return False
        elif op == "configure":
            if frame["revision"] <= self.revision:
                return self.reject(ident, "revision", "Revisions must increase")
            try:
                self.configure(frame)
            except (TypeError, ValueError) as error:
                return self.reject(ident, "configure", str(error))
        elif op == "interrupt":
            value = "already_done"
        elif not self.revision:
            return self.reject(ident, "state", "Configure first")
        elif op == "eval":
            if frame["revision"] != self.revision:
                return self.reject(ident, "revision", "Wrong revision")
            value = await self.evaluate(frame)
            value.update(last_seq=self.seq, reusable=not self.pending, truncated=self.truncated)
        elif op == "capture":
            try:
                value = self.capture(frame)
            except ValueError as error:
                return self.reject(ident, "blob", str(error))
        elif op == "restore":
            try:
                data = self.blob(ident, frame["source"], self.limits.get("state_bytes", 1 << 20))
                if not self.fresh or frame["codec"] != CODEC:
                    raise ValueError("Expected fresh peer and matching codec")
                values, self.tracked = restore_state(data, self.scope)
                self.scope.update(values)
                self.fresh = False
            except (ValueError, TypeError, OverflowError, RuntimeError) as error:
                return self.reject(ident, "codec", str(error))
        else:
            return self.reject(ident, "state", "Unexpected operation")
        self.reply(ident, value)
