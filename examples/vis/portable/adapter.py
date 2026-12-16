"""Single-package subset of the Vis extension peer. Trusted source only."""

import json
from blockether.vis import Extension


class Fault(Exception):
    pass


def bind(source, declaration):
    if declaration.get("contract_version") != 2 or declaration.get("groups"):
        raise Fault("unsupported", "Expected a flat package declaration.")
    scope = {"__name__": "__vis_extension__"}
    exec(source, scope)
    ext = scope.get("ext")
    if not isinstance(ext, Extension):
        raise Fault("missing-tool", "Bind tools with ext = Extension().")
    tools = {}
    for tool in declaration["tools"]:
        name = tool["id"]
        if name not in ext.handlers or name in tools:
            raise Fault("missing-tool", "Expected one handler for " + name)
        params = tool["parameters"]
        if tool["result"]["type"] != "string" or any(
            row["type"] != "string" or not row.get("required") for row in params
        ):
            raise Fault("unsupported", "Only required strings and string results are supported.")
        tools[name] = (ext.handlers[name], [row["name"] for row in params])
    return tools


class Worker:
    def __init__(self, source):
        self.source = source
        self.ready = False
        self.tools = None
        self.stopped = False

    async def dispatch(self, request):
        op = request["op"]
        if self.stopped:
            raise Fault("unsupported", "Worker stopped.")
        if op == "stop":
            self.stopped = True
            return None
        if op == "hello":
            if self.ready or request["protocol_version"] != 1 or request["role"] != "extension":
                raise Fault("protocol-mismatch", "Expected the extension role.")
            self.ready = True
            return {"protocol_version": 1, "capabilities": []}
        if self.ready and op == "bind" and self.tools is None:
            declaration = request["declaration"]
            entry = declaration.get("implementations", {}).get("python")
            if entry != "extension.py" or request.get("implementation") != entry:
                raise Fault("invalid-entry", "Select the declared extension.py entry.")
            self.tools = bind(self.source, declaration)
            return {"bound": sorted(self.tools)}
        if self.tools is not None and op == "call":
            name = request["target"]
            if request["kind"] != "tool" or name not in self.tools:
                raise Fault("unknown-target", "Select a bound tool.")
            handler, keys = self.tools[name]
            args = request["arguments"]
            if not isinstance(args, dict) or len(args) != len(keys) or any(
                not isinstance(args.get(key), str) for key in keys
            ):
                raise TypeError("Expected the declared string arguments.")
            result = await handler(*[args[key] for key in keys])
            if not isinstance(result, str):
                raise TypeError("Expected a string result.")
            return result
        raise Fault("unsupported", "Operation not available in this worker state.")

    async def reply(self, line):
        reply = {"id": None}
        try:
            request = json.loads(line)
            reply["id"] = request["id"]
            reply["value"] = await self.dispatch(request)
        except Fault as error:
            code, message = error.args
            reply["error"] = {"code": code, "message": message}
        except Exception as error:
            reply["error"] = {"code": "extension-error", "message": str(error)}
        return json.dumps(reply)
