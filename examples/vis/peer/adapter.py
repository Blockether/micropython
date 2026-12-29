"""Experimental Vis session peer. Trusted blocks and one interpreter per peer."""

import asyncio
import asyncio.core as core
import binascii
import builtins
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
SHELL = "powershell" if sys.platform == "win32" else "bash"
PROCESS_TOOLS = (SHELL, SHELL + "_wait", SHELL + "_operation")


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


def rounded_ratio(n, d):
    q, r = divmod(n, d)
    return q + 1 if 2 * r > d or (2 * r == d and q % 2) else q


def state_float(value):
    # MicroPython's float printer is not round-trip safe. Round the exact
    # binary64 to 17 significant decimal digits, sufficient for both peers.
    if not math.isfinite(value):
        raise ValueError("Non-finite float")
    if not value:
        return b"-0.0" if math.copysign(1, value) < 0 else b"0.0"
    # Keep compact rows within the capture budget when the printer is exact.
    text = str(value)
    if len(text) <= 25 and ("." in text or "e" in text):
        try:
            if read_float(text) == value:
                return text.encode()
        except (ValueError, OverflowError):
            pass
    fraction, power = math.frexp(abs(value))
    n = int(fraction * (1 << 53)) << max(power - 53, 0)
    d = 1 << max(53 - power, 0)
    exponent = len(str(n)) - len(str(d))
    if n * 10 ** max(-exponent, 0) < d * 10 ** max(exponent, 0):
        exponent -= 1
    exponent -= 16
    digits = rounded_ratio(n * 10 ** max(-exponent, 0), d * 10 ** max(exponent, 0))
    return (("-" if value < 0 else "") + str(digits) + "e" + str(exponent)).encode()


def read_float(token):
    # Round the original decimal, not json.loads' approximation. Bound
    # powers before constructing integers, even for an untrusted exponent.
    sign = -1 if token.startswith("-") else 1
    text = token[1:] if sign < 0 else token
    mantissa, *power = text.split("e")
    whole, *fraction = mantissa.split(".")
    if (
        len(power) > 1
        or len(fraction) > 1
        or not whole.isdigit()
        or len(whole) > 1
        and whole[0] == "0"
        or fraction
        and not fraction[0].isdigit()
    ):
        raise ValueError("Invalid checkpoint float")
    exponent = 0
    if power:
        digits = power[0]
        if digits.startswith(("+", "-")):
            digits = digits[1:]
        if not digits.isdigit() or len(digits) > 3:
            raise ValueError("Invalid checkpoint exponent")
        exponent = int(power[0])
    tail = fraction[0] if fraction else ""
    exponent -= len(tail)
    n = int(whole + tail)
    if not n:
        if text != "0.0":
            raise ValueError("Invalid checkpoint zero")
        return sign * 0.0
    if not -340 <= exponent <= 308:
        raise ValueError("Invalid checkpoint exponent")
    n *= 10 ** max(exponent, 0)
    d = 10 ** max(-exponent, 0)
    power = len(bin(n)) - len(bin(d))
    if n << max(-power, 0) < d << max(power, 0):
        power -= 1
    power = max(power - 52, -1074)
    bits = rounded_ratio(n << max(-power, 0), d << max(power, 0))
    value = math.ldexp(float(bits), power)
    if not value or not math.isfinite(value):
        raise ValueError("Out of range checkpoint float")
    return sign * value


def state_row(entry, line=None):
    # Rebuild compact JSON to check separators and escaping. Only float
    # tokens need their original spelling when reading a CPython row.
    data = bytearray()

    def write(item, depth):
        # The deepest state path has a tag, a pair list and a pair per dict.
        if depth > 1 + 3 * 24 or type(item) is dict:
            raise ValueError("Invalid state entry")
        if type(item) is list:
            data.extend(b"[")
            for i, child in enumerate(item):
                if i:
                    data.extend(b",")
                if line is not None and type(child) is float:
                    start = end = len(data)
                    while end < len(line) and line[end] in b"0123456789e+.-" and end - start < 25:
                        end += 1
                    token = line[start:end]
                    item[i] = read_float(token.decode())
                    data.extend(token)
                else:
                    write(child, depth + 1)
            data.extend(b"]")
        elif type(item) is float:
            data.extend(state_float(item))
        else:
            data.extend(encode(item))

    write(entry, 0)
    if line is not None and data != line:
        raise ValueError("Non-canonical state entry")
    return data


def state_value(value, nodes, writing=None, depth=0, refs=None):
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
        return value
    if writing is None:
        if kind is not list or len(value) != 2:
            raise ValueError("Invalid state collection")
        tag, items = value
        if refs is None:
            refs = {"ref": [], "setref": [], "frozenref": []}
        if tag in ("ref", "setref", "frozenref"):
            if type(items) is not int or not 0 <= items < len(refs[tag]):
                raise ValueError("Invalid checkpoint reference")
            return refs[tag][items]
        if type(items) is not list:
            raise ValueError("Invalid state collection")
        if tag == "list":
            result = []
            refs["ref"].append(result)
            for item in items:
                result.append(state_value(item, nodes, None, depth + 1, refs))
            return result
        if tag == "dict":
            result = {}
            refs["ref"].append(result)
            for pair in items:
                if type(pair) is not list or len(pair) != 2 or type(pair[0]) is not str:
                    raise ValueError("Invalid state pair")
                key = state_value(pair[0], nodes, None, depth + 1)
                if key in result:
                    raise ValueError("Duplicate state key")
                result[key] = state_value(pair[1], nodes, None, depth + 1, refs)
            return result
        if tag in ("tuple", "set", "frozenset"):
            if tag == "set":
                result = set()
                refs["setref"].append(result)
            children = [state_value(item, nodes, None, depth + 1, refs) for item in items]
            if tag == "set":
                result.update(children)
                return result
            result = tuple(children) if tag == "tuple" else frozenset(children)
            refs["frozenref"].append(result)
            return result
        if tag == "revisit" and len(items) == 2 and type(items[0]) is list:
            for child in items[0]:
                state_value(child, nodes, None, depth + 1, refs)
            return state_value(["frozenref", items[1]], nodes, None, depth + 1, refs)
    elif kind in (tuple, frozenset):
        saved, pending = writing[0]["frozenref"], writing[1]["frozenref"]
        ident = id(value)
        if ident in saved:
            return ["frozenref", saved[ident]]
        if ident in pending:
            return ["frozenref", pending[ident]]
        children = [state_value(item, nodes, writing, depth + 1) for item in value]
        # A child list can finish this tuple before the outer traversal.
        if ident in pending:
            return ["revisit", [children, pending[ident]]]
        pending[ident] = len(saved) + len(pending)
        return [kind.__name__, children]
    elif kind in (list, dict, set):
        # Number containers in preorder. Commit indexes only for accepted rows.
        tag = "setref" if kind is set else "ref"
        saved, pending = writing[0][tag], writing[1][tag]
        ident = id(value)
        if ident in saved:
            return [tag, saved[ident]]
        if ident in pending:
            return [tag, pending[ident]]
        pending[ident] = len(saved) + len(pending)
        if kind is list or kind is set:
            return [
                kind.__name__,
                [state_value(item, nodes, writing, depth + 1) for item in value],
            ]
        pairs = []
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("Non-string key")
            pairs.append(
                [
                    state_value(key, nodes, writing, depth + 1),
                    state_value(item, nodes, writing, depth + 1),
                ]
            )
        return ["dict", pairs]
    raise ValueError("Unsupported checkpoint value")


def canonical_controls(line):
    # Older writers used long escapes for these two control characters.
    if b"\\u0008" not in line and b"\\u000c" not in line:
        return line
    out = bytearray()
    start = 0
    while True:
        pos = line.find(b"\\", start)
        if pos < 0:
            out.extend(line[start:])
            return bytes(out)
        out.extend(line[start:pos])
        token = line[pos : pos + 6]
        if token in (b"\\u0008", b"\\u000c"):
            out.extend(b"\\b" if token == b"\\u0008" else b"\\f")
            start = pos + 6
        else:
            # Skip the entire escape, including a literal backslash.
            out.extend(line[pos : pos + 2])
            start = pos + 2


def restore_state(data, scope):
    refs = {"ref": [], "setref": [], "frozenref": []}
    result = {}
    tracked = {}
    nodes = [1000000]
    start = 0
    while start < len(data):
        end = data.find(b"\n", start)
        if end < 0:
            raise ValueError("Incomplete state entry")
        line = canonical_controls(data[start:end])
        entry = json.loads(line.decode("utf-8", "strict"))
        if not start and type(entry) is dict:
            rows = entry.get("definitions")
            if (
                len(entry) != 1
                or type(rows) is not list
                or len(rows) > declarations.TRACKED
                or encode(entry) != line
            ):
                raise ValueError("Invalid state header")
            segments = {}
            for row in rows:
                if type(row) is not list or len(row) != 2:
                    raise ValueError("Invalid definition")
                name, segment = row
                if not state_name(name) or name in segments or type(segment) is not str:
                    raise ValueError("Invalid or conflicting definition")
                segments[name] = segment
            # Resolve math imports before helpers regardless of declaration order.
            for name in sorted(segments, key=lambda key: segments[key].startswith("def")):
                segment = segments[name]
                bound, value = declarations.parse(segment, scope, result)
                if name != bound:
                    raise ValueError("Mismatched definition")
                tracked[name] = declarations.entry(segment, value)
                result[name] = value
            start = end + 1
            continue
        if type(entry) is not list or len(entry) != 2:
            raise ValueError("Expected state entry")
        state_row(entry, line)
        name, value = entry
        if not state_name(name) or name in result:
            raise ValueError("Invalid or conflicting state name")
        result[name] = state_value(value, nodes, refs=refs)
        start = end + 1
    return result, tracked


# Leave room for the reply within the gateway's 250 ms interrupt grace.
_DRAIN_MS = 200


async def drain(children):
    # A finally clause can spawn more work or suppress cancellation. Cancelling
    # a to_thread waiter does not stop its native worker. Keep pumping the wire
    # until both are idle and never reuse a worker if cleanup does not converge.
    start = core.ticks()
    while children or _vis_block.threads_active():
        if core.ticks_diff(core.ticks(), start) >= _DRAIN_MS:
            raise SystemExit("Guest tasks refused cancellation")
        for task in children:
            task.cancel()
        await asyncio.sleep_ms(1)


class Output:
    def __init__(self, peer, stream):
        self.peer = peer
        self.stream = stream

    def write(self, text):
        if hasattr(_vis, "check_owner"):
            _vis.check_owner()
        if not isinstance(text, str):
            raise TypeError("write() requires a string")
        self.peer.emit(self.stream, text)
        return len(text)

    def flush(self):
        pass


class Peer:
    def __init__(self, wire):
        self.wire = wire
        self.scope = {}
        self.tracked = {}
        self.shadowed = {}
        self.injected = {}
        self.fold_tool = None
        self.fold_sites = {}
        self.limits = None
        self.revision = self.sent = self.active = 0
        self.fresh = True
        self.pending = {}
        self.process_enabled = False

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
            tools[name] = tool
        bindings = dict(__name__="__vis_session__", print=self.output, asyncio=asyncio, json=json)
        session.bind(bindings, frame["context"], tools, revision, self.invoke)
        for key in bindings:
            if key in self.scope and key not in self.injected:
                raise ValueError("Binding collision: " + key)
        for key, old in self.injected.items():
            if self.scope.get(key) is old:
                self.scope.pop(key, None)
        for key in list(self.shadowed):
            if key not in bindings:
                self.scope.setdefault(key, self.shadowed.pop(key))
        self.scope.update(bindings)
        self.injected = bindings
        self.fold_tool = None
        if tools.get("fold_session", {}).get("id") == "fold_session":
            self.fold_tool = bindings["fold_session"]
        self.revision = revision
        ids = {tool["id"] for tool in frame["tools"]}
        self.process_enabled = all(name in ids for name in PROCESS_TOOLS)

    def output(self, *args, sep=" ", end="\n", file=None, flush=False):
        if sep is None:
            sep = " "
        if end is None:
            end = "\n"
        if not isinstance(sep, str) or not isinstance(end, str):
            raise TypeError("sep and end must be strings or None")
        if file is None:
            file = sys.stdout if hasattr(sys, "stdout") else Output(self, "stdout")
        # Keep simple prints in one frame. Flush the prefix before calling
        # user code: __str__ may write to the same stream or raise.
        parts = []
        for i, arg in enumerate(args):
            if i:
                parts.append(sep)
            if parts and arg is not None and type(arg) not in (str, int, float, bool, bytes):
                file.write("".join(parts))
                parts = []
            parts.append(str(arg))
        parts.append(end)
        file.write("".join(parts))
        if flush:
            file.flush()

    def emit(self, stream, text):
        while self.active and text and self.seq < self.limits.get("output_events", 2048):
            size = min(self.remaining, self.limits.get("output_event_bytes", 16384))
            chunk = text[:size]
            while len(chunk.encode()) > size:
                chunk = chunk[: len(chunk) // 2]
            if not chunk:
                break
            self.seq += 1
            self.remaining -= len(chunk.encode())
            self.wire.send(
                dict(event="output", eval=self.active, seq=self.seq, stream=stream, text=chunk)
            )
            text = text[len(chunk) :]
        if text:
            self.truncated = True

    def request(self, op, slot, **fields):
        self.sent += 1
        self.pending[self.sent] = slot
        self.wire.send(dict(id=self.sent, op=op, eval=self.active, **fields))
        return self.sent

    def start_call(self, revision, tool, args, cleanup=False, site=None):
        if (
            revision != self.revision
            or not self.active
            or self.task.done()
            or (self.interrupted and not cleanup)
        ):
            raise RuntimeError("Stale tool call")
        if len(self.pending) >= self.limits.get("pending_invokes", 16) or not self.calls_left:
            raise ValueError("Too many calls")
        check_json(args)
        data = encode(args)
        if len(data) > self.limits.get("args_bytes", 1 << 20):
            raise ValueError("Arguments too large")
        self.calls_left -= 1
        slot = [asyncio.Event()]
        fields = {"revision": revision, "tool": tool}
        if tool == "fold_session" and site in self.fold_sites:
            key, gist, start, end = self.fold_sites.pop(site)
            if (type(args.get("key")) is str and args["key"] == key
                    and type(args.get("gist")) is str and args["gist"] == gist):
                fields["fold_span"] = {"start": start, "end": end}
        if len(data) > CHUNK or len(data) + 512 > self.limits.get("frame_bytes", 2 << 20):
            ident = self.request("invoke", slot, args_blob=seal(data), **fields)
            self.wire.send_bulk(ident, data)
        else:
            self.request("invoke", slot, args=args, **fields)
        return slot

    async def invoke(self, revision, tool, args, site=None):
        slot = self.start_call(revision, tool, args, site=site)
        await slot[0].wait()
        return self.call_result(slot)

    def call_result(self, slot):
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
            # The evaluation owns its children until cleanup finishes, even
            # if its top-level task has already returned.
            accepted = frame["eval"] == self.active
            self.reply(ident, "accepted" if accepted else "already_done")
            if accepted:
                self.interrupted = True
                # Task.cancel forwards down the direct await chain. Never
                # cancel the running leaf twice: we raise into it below.
                leaf = self.task
                while isinstance(leaf.data, core.Task):
                    leaf = leaf.data
                if current is not leaf and not self.task.done():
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
        sites = session.fold_sites(source, self.fold_tool, self.fold_sites)
        block = _vis_block.compile(source, self.scope, sites)
        prev = _vis_block.swap_locals(self.scope)
        try:
            result = block()
            if result is not None:
                await result
        finally:
            _vis_block.swap_locals(prev)
        declarations.record(source, self.scope, self.tracked)

    async def evaluate(self, frame):
        # The wire owns separate descriptors. Redirect only for this eval,
        # including its child tasks and their cancellation handlers.
        if not hasattr(sys, "stdout"):
            return await self.run_block(frame)
        stdout, stderr, original = sys.stdout, sys.stderr, builtins.print
        try:
            sys.stdout = Output(self, "stdout")
            sys.stderr = Output(self, "stderr")
            builtins.print = self.output
            return await self.run_block(frame)
        finally:
            builtins.print = original
            sys.stdout, sys.stderr = stdout, stderr

    async def run_block(self, frame):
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
        self.task = core.create_task(self.execute(text))
        self.reader = core.create_task(self.pump())
        core._live_tasks = children = set()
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
                await drain(children)
            finally:
                _vis.watch(-1, None, None)
                core._live_tasks = None
            reader = self.reader
            for call in list(self.pending):
                self.request("invoke_cancel", None, call=call)
            while self.pending and not reader.done():
                await asyncio.sleep_ms(1)
            reader.cancel()
            self.fold_sites.clear()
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
        scope, injected = self.scope, self.injected
        if self.shadowed:
            # Include validated checkpoint names hidden by newly installed tools.
            scope = self.shadowed.copy()
            for name, value in self.scope.items():
                if name not in injected:
                    scope[name] = value
            injected = {}
        rows = list(declarations.capture(scope, injected, self.tracked))
        if rows:
            header = encode(dict(definitions=rows)) + b"\n"
            if len(header) > maximum:
                raise ValueError("State definitions exceed the capture limit")
            data.extend(header)
        declared = {row[0] for row in rows}
        saved = {"ref": {}, "setref": {}, "frozenref": {}}
        for name, value in scope.items():
            if name in injected or name in declared or type(name) is str and name.startswith("__"):
                continue
            valid = state_name(name)
            try:
                if not valid:
                    raise ValueError("Invalid state name")
                pending = {"ref": {}, "setref": {}, "frozenref": {}}
                row = state_row([name, state_value(value, nodes, (saved, pending))]) + b"\n"
                if len(data) + len(row) > maximum:
                    raise ValueError("State value exceeds the capture limit")
                data.extend(row)
                for tag in saved:
                    saved[tag].update(pending[tag])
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
            value = dict(
                protocol_version=2, role="session", features=[], limits=self.limits, codec=CODEC
            )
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
                # Validate before resolving collisions, including duplicate names.
                self.shadowed = {key: values.pop(key) for key in self.injected if key in values}
                self.scope.update(values)
                self.fresh = False
            except (ValueError, TypeError, OverflowError, RuntimeError) as error:
                return self.reject(ident, "codec", str(error))
        else:
            return self.reject(ident, "state", "Unexpected operation")
        self.reply(ident, value)
