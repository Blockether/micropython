"""One reviewed package, no host services. The host must isolate the VM."""

import json

FRAME_BYTES = 20 << 20
SCALARS = {"string": str, "integer": int, "boolean": bool}
FIELDS = {
    "hello": ("protocol_version", "role", "limits"),
    "bind": ("implementation", "package_dir", "prepared", "declaration"),
    "call": ("call", "target", "kind", "arguments", "context"),
    "cancel": ("call",),
    "stop": (),
}


class Fault(Exception):
    pass


def number(value):
    return type(value) is int and 0 < value <= 9007199254740991


def name(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and bool(value.strip())


def same(a, b):
    # Python equality alone accepts true in place of 1.
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return len(a) == len(b) and all(k in b and same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def check_declaration(declaration):
    if (
        not isinstance(declaration, dict)
        or not same(declaration.get("contract_version"), 2)
        or declaration.get("implementations") not in (
            {"python": "extension.py"},
            {"micropython": "extension.py"},
            {"python": "extension.py", "micropython": "extension.py"},
        )
        or not name(declaration.get("name"))
        or not isinstance(declaration.get("tools"), list)
        or not 1 <= len(declaration["tools"]) <= 4096
        or any(k not in ("contract_version", "name", "version", "description", "category",
                         "alias", "tools", "implementations", "prompt") for k in declaration)
    ):
        raise Fault("unsupported", "Expected a flat Python tools package.")
    tools = {}
    for tool in declaration["tools"]:
        if not isinstance(tool, dict):
            raise Fault("unsupported", "Expected a tool object.")
        target = tool.get("id")
        result = tool.get("result")
        if (
            not name(target) or target in tools
            or any(k not in ("id", "doc", "parameters", "result") for k in tool)
            or not isinstance(result, dict) or len(result) != 1
            or result.get("type") not in tuple(SCALARS)
            or not isinstance(tool.get("parameters"), list)
        ):
            raise Fault("unsupported", "Expected unique tools with scalar results.")
        parameters = {}
        for row in tool["parameters"]:
            if not isinstance(row, dict):
                raise Fault("unsupported", "Expected a parameter object.")
            key = row.get("name")
            if (
                not name(key) or key in parameters or row.get("type") not in tuple(SCALARS)
                or row.get("required") is not True
                or any(k not in ("name", "doc", "type", "required") for k in row)
            ):
                raise Fault("unsupported", "Expected unique required scalar parameters.")
            parameters[key] = SCALARS[row["type"]]
        tools[target] = parameters, SCALARS[result["type"]]
    return tools


def bind(source, declaration, bindings):
    from blockether.vis import Extension

    tools = check_declaration(declaration)
    scope = {"__name__": "__vis_extension__"}
    if bindings is not None:
        # The SDK looks up the Python entry. Only project the exact entry
        # already verified against the snapshot and the allowlist above.
        if "python" not in declaration["implementations"]:
            declaration = dict(declaration, implementations={"python": "extension.py"})
        package = bindings.PackageBindings(declaration)
        token = bindings.current.set(package)
        try:
            exec(source, scope)
            ext = scope.get("ext")
            if not isinstance(ext, Extension) or ext._package is not package:
                raise Fault("missing-tool", "Register the package on ext.")
            package.finish(ext._methods)
        finally:
            bindings.current.reset(token)
        if set(package.tool_targets()) != set(tools):
            raise Fault("missing-tool", "Register exactly the declared tools on ext.")
        return tools, package.invoke_tool

    exec(source, scope)
    ext = scope.get("ext")
    if not isinstance(ext, Extension) or set(ext.handlers) != set(tools):
        raise Fault("missing-tool", "Register exactly the declared tools on ext.")
    handlers = {key: ext.handlers[key] for key in tools}
    return tools, lambda target, args: handlers[target](**args)


def decode(line, maximum):
    if len(line.encode() if isinstance(line, str) else line) > maximum:
        raise ValueError("Oversize frame")
    request = json.loads(line)
    if not isinstance(request, dict) or not number(request.get("id")):
        raise ValueError("Missing or invalid frame id")
    return request


def error(code, message):
    return {"error": {"code": code, "message": message.strip()[:4096] or code}}


class Worker:
    def __init__(self, load, bindings=None):
        self.bindings = bindings
        self.load = load
        self.ready = False
        self.tools = None
        self.stopped = False
        self.maximum = FRAME_BYTES
        self.active = {}

    async def dispatch(self, request):
        op = request.get("op")
        fields = FIELDS.get(op)
        if self.stopped or fields is None or len(request) != len(fields) + 2 or any(
            key not in request for key in fields
        ):
            raise Fault("unsupported", "Unexpected operation or fields.")
        if op == "stop":
            self.stopped = True
            for task in self.active.values():
                task.cancel()
            return None
        if op == "hello":
            limits = request["limits"]
            if (self.ready or not same(request["protocol_version"], 1)
                    or request["role"] != "extension" or not isinstance(limits, dict)):
                raise Fault("protocol-mismatch", "Expected the extension role.")
            maximum = limits.get("frame_bytes", FRAME_BYTES)
            if not number(maximum) or maximum < 256:
                raise Fault("protocol-mismatch", "Invalid frame limit.")
            self.maximum = min(maximum, FRAME_BYTES)
            self.ready = True
            return {"protocol_version": 1, "capabilities": []}
        if self.ready and op == "bind" and self.tools is None:
            if request["implementation"] != "extension.py":
                raise Fault("invalid-entry", "Select the declared extension.py entry.")
            if request["prepared"] != {}:
                raise Fault("unsupported", "Prepared data is not supported.")
            source, trusted = self.load(request["package_dir"])
            if not same(trusted, request["declaration"]):
                raise Fault("invalid-declaration", "Declaration differs from the reviewed package.")
            self.tools, self.invoke = bind(source, trusted, self.bindings)
            return {"bound": sorted(self.tools)}
        if self.tools is not None and op in ("call", "cancel"):
            call = request["call"]
            if not (name(call) or number(call)):
                raise Fault("invalid-call", "Invalid call id.")
            if op == "cancel":
                task = self.active.get(call)
                if task is not None:
                    task.cancel()
                return None
            target = request["target"]
            if request["kind"] != "tool" or not name(target) or target not in self.tools:
                raise Fault("unknown-target", "Select a bound tool.")
            context = request["context"]
            if (not isinstance(context, dict)
                    or any(k not in ("session", "has_attachment_store") for k in context)
                    or not isinstance(context.get("has_attachment_store", False), bool)):
                raise Fault("invalid-call", "Invalid call context.")
            if "session" in context:
                session = context["session"]
                if not isinstance(session, dict) or len(session) != 1 or not name(session.get("id")):
                    raise Fault("invalid-call", "Expected a session id.")
            parameters, expected = self.tools[target]
            args = request["arguments"]
            if not isinstance(args, dict) or len(args) != len(parameters) or any(
                type(args.get(key)) is not kind for key, kind in parameters.items()
            ):
                raise TypeError("Expected the declared arguments.")
            result = self.invoke(target, args)
            # MicroPython implements coroutines as generators.
            if hasattr(result, "send"):
                result = await result
            if type(result) is not expected:
                raise TypeError("Expected the declared result type.")
            return result
        raise Fault("unsupported", "Operation not available in this worker state.")

    def encode(self, ident, result):
        result["id"] = ident
        line = json.dumps(result)
        if len(line.encode()) > self.maximum:
            result = error("frame-limit", "Reply exceeds the frame limit.")
            result["id"] = ident
            return json.dumps(result)
        return line

    async def respond(self, request):
        try:
            result = {"value": await self.dispatch(request)}
        except Fault as fault:
            result = error(*fault.args)
        except Exception as exc:
            result = error("extension-error", str(exc))
        return self.encode(request["id"], result)

    async def reply(self, line):
        return await self.respond(decode(line, self.maximum))
