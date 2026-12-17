"""One reviewed package, optional SDK services. The host must isolate the VM."""

import json
import sys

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


def check_declaration(declaration, backend=None):
    if not isinstance(declaration, dict) or declaration.get("implementations") not in (
        {"python": "extension.py"},
        {"micropython": "extension.py"},
        {"python": "extension.py", "micropython": "extension.py"},
    ):
        raise Fault("unsupported", "Expected a Python tools package.")
    if backend is not None:
        backend.check_declaration(declaration)
    return check_tools(declaration, backend is not None)


def check_tools(declaration, services=False):
    extra = ("settings", "permissions", "apps", "app_actions") if services else ()
    if (
        not same(declaration.get("contract_version"), 2)
        or not name(declaration.get("name"))
        or not isinstance(declaration.get("prompt", ""), str)
        or not isinstance(declaration.get("tools"), list)
        or not isinstance(declaration.get("groups", []), list)
        or any(
            k
            not in (
                "contract_version",
                "name",
                "version",
                "description",
                "category",
                "alias",
                "tools",
                "groups",
                "implementations",
                "prompt",
            )
            + extra
            for k in declaration
        )
    ):
        raise Fault("unsupported", "Expected a Python tools package.")
    groups = {None: declaration["tools"]}
    for group in declaration.get("groups", []):
        if (
            not isinstance(group, dict)
            or len(group) != 2
            or not name(group.get("namespace"))
            or group["namespace"] in groups
            or not isinstance(group.get("methods"), list)
            or not group["methods"]
        ):
            raise Fault("unsupported", "Expected unique tool groups with methods.")
        groups[group["namespace"]] = group["methods"]
    tools = {}
    for namespace, rows in groups.items():
        for tool in rows:
            if (
                not isinstance(tool, dict)
                or not name(tool.get("id"))
                or any(k not in ("id", "doc", "parameters", "result") for k in tool)
                or not isinstance(tool.get("parameters"), list)
            ):
                raise Fault("unsupported", "Expected a tool with parameters.")
            target = tool["id"]
            if namespace is not None:
                if target.startswith("_") or "." in target:
                    raise Fault("unsupported", "Expected a public method name.")
                target = namespace + "." + target
            if target in tools:
                raise Fault("unsupported", "Duplicate tool.")
            tools[target] = (
                parameters(tool["parameters"]),
                result_type(tool.get("result"), services),
            )
    if not 1 <= len(tools) <= 4096:
        raise Fault("unsupported", "Expected 1 to 4096 tools.")
    return tools


def value_types(kind):
    if kind in tuple(SCALARS):
        return (SCALARS[kind],)
    if kind == "array":
        return (list,)
    if (
        isinstance(kind, list)
        and len(kind) == 2
        and kind[1] == "null"
        and kind[0] in tuple(SCALARS)
    ):
        return (SCALARS[kind[0]], type(None))
    raise Fault("unsupported", "Expected a scalar, nullable scalar or array.")


def parameters(rows):
    params = {}
    names = set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or not name(row.get("name"))
            or type(row.get("required")) is not bool
            or not isinstance(row.get("aliases", []), list)
            or any(k not in ("name", "doc", "type", "required", "default", "aliases") for k in row)
        ):
            raise Fault("unsupported", "Invalid parameter.")
        for key in [row["name"]] + row.get("aliases", []):
            if not name(key) or key in names:
                raise Fault("unsupported", "Expected unique parameters and aliases.")
            names.add(key)
        kinds = value_types(row.get("type"))
        if "default" in row and (row["required"] or type(row["default"]) not in kinds):
            raise Fault("unsupported", "Invalid default.")
        params[row["name"]] = kinds, row["required"]
    return params


def result_type(schema, services=False):
    if services and schema == {"type": "object"}:
        return dict
    if isinstance(schema, dict):
        if len(schema) == 1 and schema.get("type") in tuple(SCALARS):
            return SCALARS[schema["type"]]
        props = schema.get("properties")
        required = schema.get("required")
        if (
            len(schema) == 4
            and schema.get("type") == "object"
            and schema.get("additionalProperties") is False
            and isinstance(props, dict)
            and isinstance(required, list)
            and len(required) == len(props)
            and all(
                name(k)
                and k in required
                and isinstance(v, dict)
                and len(v) == 1
                and v.get("type") in tuple(SCALARS)
                for k, v in props.items()
            )
        ):
            return {k: SCALARS[v["type"]] for k, v in props.items()}
    raise Fault("unsupported", "Expected a scalar or closed scalar record result.")


def checked_result(result, expected, sdk):
    if isinstance(expected, dict):
        record = None
        if not isinstance(result, dict):
            from dataclasses import fields, is_dataclass

            if is_dataclass(result) and not isinstance(result, type):
                record = result
                result = {
                    f.name: getattr(result, f.name)
                    for f in fields(result)
                    if not f.name.startswith("_")
                }
        if record is not None and sdk:
            from blockether.vis._record_wire import (
                _derived_names,
                _derived_text,
                add_properties,
                record_value,
            )

            add_properties(record, result, _derived_names(type(record)))
        if (
            type(result) is dict
            and len(result) == len(expected)
            and all(type(result.get(k)) is v for k, v in expected.items())
        ):
            if record is not None and sdk:
                return record_value(type(record).__name__, result, text=_derived_text(record))
            return result
    elif type(result) is expected:
        return result
    raise TypeError("Expected the declared result type.")


class BoundMethod:
    # inspect.signature understands bound methods, but the SDK also expects
    # CPython's __func__ and __self__ attributes on them.
    def __init__(self, method):
        from inspect import signature

        self.method = method
        self.__signature__ = signature(method)

    def __call__(self, *args, **kwargs):
        return self.method(*args, **kwargs)


class BoundGroup:
    # MicroPython binds methods on lookup but lacks function.__get__. Give the
    # SDK instance attributes so its normal signature checks see bound methods.
    def __init__(self, obj, methods):
        from inspect import getattr_static, isfunction

        for method in methods:
            key = method["id"]
            if not isfunction(getattr_static(obj, key, None)):
                raise Fault("missing-tool", "Expose a Python method for " + key)
            setattr(self, key, BoundMethod(getattr(obj, key)))


def ordered_parameters(rows):
    # MicroPython's sorted() is unstable. The SDK needs a stable partition.
    return [p for p in rows if p["required"]] + [p for p in rows if not p["required"]]


def finish_sdk(ext, package, declaration, tools):
    for group in declaration.get("groups", []):
        namespace = group["namespace"]
        if namespace in package.exposed:
            package.exposed[namespace] = BoundGroup(package.exposed[namespace], group["methods"])
    package.finish(ext._methods)
    if set(package.tool_targets()) != set(tools):
        raise Fault("missing-tool", "Register exactly the declared tools on ext.")
    return tools, package.invoke_tool


def bind(source, declaration, bindings, source_dir, backend=None):
    from blockether.vis import Extension

    tools = check_declaration(declaration, backend)
    views = None
    if "apps" in declaration or "app_actions" in declaration:
        from views import Digest, Views, require_sync

        views = Views(declaration, tools, backend)
    if source_dir is not None:
        sys.path.extend(source_dir)
    scope = {"__name__": "__vis_extension__"}
    if bindings is not None:
        # The SDK looks up the Python entry. Only project the exact entry
        # already verified against the snapshot and the allowlist above.
        if "python" not in declaration["implementations"]:
            declaration = dict(declaration, implementations={"python": "extension.py"})
        # Aliases are resolved by the host. SDK alias wrappers for direct Python
        # calls need dict.keys().isdisjoint, which MicroPython does not provide.
        declaration = json.loads(json.dumps(declaration))
        for group in [declaration["tools"]] + [
            g["methods"] for g in declaration.get("groups", [])
        ]:
            for tool in group:
                for row in tool["parameters"]:
                    row.pop("aliases", None)
        order = bindings._ordered_parameters
        token = None
        if views is not None:
            digest = bindings.sha256
            sync = bindings._require_sync
            bindings.sha256 = Digest
            bindings._require_sync = require_sync
        try:
            bindings._ordered_parameters = ordered_parameters
            package = bindings.PackageBindings(declaration)
            token = bindings.current.set(package)
            exec(source, scope)
            ext = scope.get("ext")
            if not isinstance(ext, Extension) or ext._package is not package:
                raise Fault("missing-tool", "Register the package on ext.")
            bound = finish_sdk(ext, package, declaration, tools)
        finally:
            bindings._ordered_parameters = order
            if views is not None:
                bindings.sha256 = digest
                bindings._require_sync = sync
            if token is not None:
                bindings.current.reset(token)
        if views is not None:
            views.bind(package)
            backend.views = views
        return bound

    exec(source, scope)
    return register(scope.get("ext"), declaration, tools)


def register(ext, declaration, tools):
    from blockether.vis import Extension

    groups = declaration.get("groups", [])
    if not isinstance(ext, Extension) or set(ext.groups) != {g["namespace"] for g in groups}:
        raise Fault("missing-tool", "Expose exactly the declared groups on ext.")
    for group in groups:
        namespace = group["namespace"]
        obj = BoundGroup(ext.groups[namespace], group["methods"])
        for method in group["methods"]:
            target = namespace + "." + method["id"]
            fn = getattr(obj, method["id"])
            if not callable(fn) or target in ext.handlers:
                raise Fault("missing-tool", "Expose each declared method exactly once.")
            ext.handlers[target] = fn
    if set(ext.handlers) != set(tools):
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
        self.backend = None
        self.views = None
        self.load = load
        self.ready = False
        self.tools = None
        self.stopped = False
        self.maximum = FRAME_BYTES
        self.active = {}

    async def dispatch(self, request):
        op = request.get("op")
        fields = FIELDS.get(op)
        if (
            self.stopped
            or fields is None
            or len(request) != len(fields) + 2
            or any(key not in request for key in fields)
        ):
            raise Fault("unsupported", "Unexpected operation or fields.")
        if op == "stop":
            self.stopped = True
            for task in self.active.values():
                task.cancel()
            return None
        if op == "hello":
            limits = request["limits"]
            if (
                self.ready
                or not same(request["protocol_version"], 1)
                or request["role"] != "extension"
                or not isinstance(limits, dict)
            ):
                raise Fault("protocol-mismatch", "Expected the extension role.")
            maximum = limits.get("frame_bytes", FRAME_BYTES)
            if not number(maximum) or maximum < 256:
                raise Fault("protocol-mismatch", "Invalid frame limit.")
            self.maximum = min(maximum, FRAME_BYTES)
            self.ready = True
            return {"protocol_version": 1, "capabilities": []}
        if self.ready and op == "bind" and self.load is not None:
            if request["implementation"] != "extension.py":
                raise Fault("invalid-entry", "Select the declared extension.py entry.")
            if request["prepared"] != {}:
                raise Fault("unsupported", "Prepared data is not supported.")
            source, trusted, source_dir = self.load(request["package_dir"])
            if not same(trusted, request["declaration"]):
                raise Fault(
                    "invalid-declaration", "Declaration differs from the reviewed package."
                )
            # Never reuse a VM after guest imports, even if registration fails.
            self.load = None
            backend = self.backend if self.bindings is not None else None
            self.tools, self.invoke = bind(source, trusted, self.bindings, source_dir, backend)
            self.views = getattr(backend, "views", None)
            targets = list(self.tools)
            if self.views is not None:
                targets.extend(self.views.targets)
            return {"bound": sorted(targets)}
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
            callback = request["kind"] == "callback" and self.views is not None
            if not name(target) or not (
                callback or request["kind"] == "tool" and target in self.tools
            ):
                raise Fault("unknown-target", "Select a bound tool.")
            context = request["context"]
            if (
                not isinstance(context, dict)
                or any(k not in ("session", "has_attachment_store") for k in context)
                or not isinstance(context.get("has_attachment_store", False), bool)
            ):
                raise Fault("invalid-call", "Invalid call context.")
            if "session" in context:
                session = context["session"]
                if (
                    not isinstance(session, dict)
                    or len(session) != 1
                    or not name(session.get("id"))
                ):
                    raise Fault("invalid-call", "Expected a session id.")
            args = request["arguments"]
            if self.views is not None:
                self.views.check_session(context)
                if callback:
                    return self.views.dispatch(target, args, context["session"]["id"])
            parameters, expected = self.tools[target]
            if (
                not isinstance(args, dict)
                or any(k not in parameters for k in args)
                or any(
                    (type(args[k]) not in kinds if k in args else required)
                    for k, (kinds, required) in parameters.items()
                )
            ):
                raise TypeError("Expected the declared arguments.")
            result = self.invoke(target, args)
            # MicroPython implements coroutines as generators.
            if hasattr(result, "send"):
                result = await result
            return checked_result(result, expected, self.bindings is not None)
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
