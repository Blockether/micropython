"""Call-scoped backend for the native SDK worker. The gateway owns all data."""

import asyncio
import base64
from blockether import vis
from blockether.vis import _binding, aio, errors
from adapter import Fault, name


class Backend:
    def __init__(self, exchange):
        self.exchange = exchange
        self.active = {}
        # The full SDK entities import CPython HTTP and thread modules. Install
        # only the host-backed operations available over this transport.
        vis.Attachment = Attachment
        vis.Session = Session
        vis.context = Context()
        aio.state = AsyncState()
        aio.tools = AsyncTools(self)

    def check_declaration(self, declaration):
        permissions = declaration.get("permissions", {})
        if (
            not isinstance(permissions, dict)
            or any(k != "env" for k in permissions)
            or not isinstance(permissions.get("env", []), list)
            or not all(name(k) for k in permissions.get("env", []))
        ):
            raise Fault("unsupported", "Expected environment permissions only.")
        settings = declaration.get("settings", [])
        if not isinstance(settings, list):
            raise Fault("unsupported", "Expected settings.")
        keys = set()
        for row in settings:
            if (
                not isinstance(row, dict)
                or not name(row.get("id"))
                or row["id"] in keys
                or not name(row.get("label"))
                or row.get("type") != "boolean"
                or type(row.get("default")) is not bool
                or any(k not in ("id", "type", "label", "default") for k in row)
            ):
                raise Fault("unsupported", "Expected distinct boolean settings.")
            keys.add(row["id"])
        self.owner = declaration["name"]
        self.settings = keys

    async def respond(self, worker, request):
        context = request.get("context")
        if not isinstance(context, dict):
            return await worker.respond(request)
        session = context.get("session")
        binding = _binding.Binding(
            self,
            "host",
            self.owner,
            session.get("id") if isinstance(session, dict) else None,
            call=dict(context, id=request["call"]),
        )
        task = asyncio.current_task()
        self.active[task] = binding
        token = _binding.current.set(binding)
        try:
            return await worker.respond(request)
        finally:
            _binding.current.reset(token)
            del self.active[task]

    def active_call(self):
        binding = _binding.current.get()
        if binding is None or self.active.get(asyncio.current_task()) is not binding:
            raise errors.NoCall("Host services require the active tool task.")
        return binding.call["id"]

    def _invoke(self, service, payload=None):
        return self.exchange(self.active_call(), service, payload)

    def call(self, op, args, binding):
        if op.startswith("state."):
            payload = {k: v for k, v in args.items() if k != "default"}
            value = self._invoke(op.replace(".", "-"), payload or None)
            return args.get("default") if value is None else value
        if op == "Setting.get":
            setting = args["self"]
            if setting["extension"] != self.owner or setting["name"] not in self.settings:
                raise errors.PermissionDenied("Expected a setting of this extension.")
            return self._invoke("setting", setting["name"])
        raise errors.NotSupported(op)


class AsyncTools:
    def __init__(self, backend):
        self.backend = backend

    async def call(self, name, args, kwargs):
        # The host resolves the target and checks access, even within a package.
        return await self.backend.exchange.tool(self.backend.active_call(), [name, args, kwargs])


class AsyncState:
    # SDK mirror_module requires a constructible ModuleType on CPython.
    def __getattr__(self, key):
        if key not in vis.state.__all__:
            raise AttributeError(key)

        async def run(*args, **kwargs):
            return getattr(vis.state, key)(*args, **kwargs)

        return run


class Context:
    def env(self, name, default=None):
        value = _binding.get("sync").backend._invoke("env", name)
        return default if value is None else value


class Session:
    @classmethod
    def current(cls):
        session = cls()
        session.id = _binding.session_id(_binding.get("sync"))
        return session


def store():
    binding = _binding.get("sync")
    if not binding.call.get("has_attachment_store"):
        raise errors.NotSupported("No attachment store in this call.")
    return binding


class Attachment:
    def __init__(self, binding, row):
        self.session_id = binding.session_id
        self.id = row["id"]
        self.filename = row.get("filename")
        self.kind = row["kind"]
        self.audience = row["audience"]
        self.media_type = row["media_type"]
        self.size = row["size"]

    @classmethod
    def publish(cls, source, *, filename=None):
        binding = store()
        payload = {"audience": "both"}
        if isinstance(source, str):
            payload["path"] = source
        elif isinstance(source, (bytes, bytearray, memoryview)) and source:
            payload["base64"] = base64.b64encode(source).decode()
            filename = filename or "artifact"
        else:
            raise TypeError("Expected a path or nonempty bytes.")
        if filename:
            payload["filename"] = filename
            if filename.lower().endswith(".txt"):
                payload["media_type_hint"] = "text/plain"
        return cls(binding, binding.backend._invoke("attach", payload))

    @classmethod
    def get(cls, target, version=None):
        binding = store()
        return cls(binding, binding.backend._invoke("attachment-get", [str(target), version]))

    @classmethod
    def list(cls, *, name=None):
        binding = store()
        return [cls(binding, row) for row in binding.backend._invoke("attachment-list", name)]

    def read(self):
        binding = store()
        if binding.session_id != self.session_id:
            raise errors.PermissionDenied("Use an attachment of the calling session.")
        data = binding.backend._invoke("attachment-read", [self.id, None])
        return base64.b64decode(data, validate=True)
