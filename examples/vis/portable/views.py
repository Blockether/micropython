"""One declared session form and its action. The gateway owns the view."""

from adapter import Fault, name
from blockether import vis
from blockether.vis import _binding


def require_sync(fn, label):
    # MicroPython uses the same generator flag for async and generator functions.
    from inspect import isfunction, isgeneratorfunction

    if not isfunction(fn) or isgeneratorfunction(fn):
        raise TypeError(label + " needs a synchronous function")


class Digest:
    # SDK callback IDs use hashlib.sha256(...).hexdigest().
    def __init__(self, value):
        from hashlib import sha256

        self.digest = sha256(value).digest()

    def hexdigest(self):
        return self.digest.hex()


class ViewEvent:
    def __init__(self, event):
        self.type = event["type"]
        self.node_id = event.get("node_id", "")
        self.values = event.get("values")
        self.submission_id = event.get("submission_id")


class UI:
    # The full SDK builders depend on CPython-only type and canvas modules.
    ViewEvent = ViewEvent

    @staticmethod
    def plaintext(key, *, label, validate=None):
        return dict(type="plaintext", name=key, label=label, validate=validate)

    @staticmethod
    def button(key, *, label, action):
        if action != "submit":
            raise TypeError("Expected a submit button.")
        return dict(type="button", id=key, label=label, action=action, is_disabled=False)

    @staticmethod
    def app(title, *nodes, key):
        return dict(title=title, nodes=list(nodes), key=key, placement="attachment")


class View:
    @staticmethod
    def attach(app, *, on_event, on_reload):
        views = _binding.get("sync").backend.views
        return views.attach(app, on_event=on_event, on_reload=on_reload)

    def __init__(self, owner, ident, validators):
        self.owner = owner
        self.id = ident
        self.validators = validators

    def set_status(self, submission_id, status):
        if self.owner.panel is not self or not name(submission_id) or not name(status):
            raise Fault("invalid-call", "Expected a live submission.")
        reply = self.owner.live(
            dict(op="submission", view_id=self.id, submission_id=submission_id, status=status)
        )
        return reply.get("submission")

    def validate(self, event):
        values = event["values"]
        errors = {}
        for key, check in self.validators.items():
            if values.get(key) in (None, "", []):
                continue
            try:
                message = check(values[key], dict(values))
                if message is False:
                    message = "is not valid"
                if message is not None and message is not True and str(message).strip():
                    errors[key] = str(message).strip()
            except Exception as exc:
                errors[key] = "could not be validated: " + str(exc)
        self.owner.live(
            dict(op="validated", view_id=self.id, request_id=event["request_id"], errors=errors)
        )


def single(rows, fields):
    if (
        not isinstance(rows, list)
        or len(rows) != 1
        or not isinstance(rows[0], dict)
        or len(rows[0]) != len(fields)
        or not all(name(rows[0].get(k)) for k in fields)
    ):
        raise Fault("unsupported", "Expected one declared session app and action.")
    return rows[0]


class Views:
    def __init__(self, declaration, tools, backend):
        app = single(declaration.get("apps"), ("key", "title", "placement", "handler"))
        action = single(declaration.get("app_actions"), ("id", "handler"))
        self.key = app["key"]
        self.action = action["id"]
        self.targets = ("apps/" + self.key, "app_actions/" + self.action)
        if (
            app["placement"] != "session"
            or "/" in self.key
            or "/" in self.action
            or any(not name(k) or k in tools for k in self.targets)
        ):
            raise Fault("unsupported", "Expected distinct session app targets.")
        self.backend = backend
        self.session = None
        self.panel = None
        self.opening = False
        vis.ui = UI
        vis.View = View

    def bind(self, package):
        handlers = {package.targets[cid]: fn for cid, fn in package.callbacks.items()}
        if not all(k in handlers for k in self.targets):
            raise Fault("missing-tool", "Bind the declared app and action.")
        self.open, self.event = (handlers[k] for k in self.targets)

    def check_session(self, context):
        session = context.get("session", {}).get("id")
        if not session or self.session not in (None, session):
            raise Fault("invalid-call", "Expected the bound app session.")

    def live(self, payload):
        return self.backend._invoke("live", payload)

    def attach(self, app, *, on_event, on_reload):
        if (
            not self.opening
            or on_event is not self.event
            or on_reload is not self.open
            or app.get("key") != self.key
            or app.get("placement") != "attachment"
        ):
            raise Fault("invalid-call", "Attach only the declared session app and callbacks.")
        nodes = []
        validators = {}
        for item in app["nodes"]:
            node = dict(item)
            check = node.pop("validate", None)
            if check is not None:
                key = node["name"]
                require_sync(check, "validate")
                if key in validators:
                    raise TypeError("Expected a validator for a unique field.")
                validators[key] = check
            nodes.append(node)
        view = dict(
            title=app["title"],
            nodes=nodes,
            key=self.key,
            placement="attachment",
            session_id=self.session,
        )
        reply = self.live(
            dict(
                op="open",
                view=view,
                validators=list(validators),
                hooks={"reload": self.targets[0]},
                on_event=self.action,
            )
        )
        if not name(reply.get("view_id")) or reply.get("is_open", True) is not True:
            raise Fault("invalid-call", "Expected an open view.")
        self.panel = View(self, reply["view_id"], validators)
        return self.panel

    def dispatch(self, target, args, session):
        if target not in self.targets:
            raise Fault("unknown-target", "Select a declared app callback.")
        if not isinstance(args, dict):
            raise Fault("invalid-call", "Expected an app payload.")
        if target == self.targets[0]:
            if args.get("key") != self.key or args.get("session_id", session) != session:
                raise Fault("invalid-call", "Expected the declared app key and session.")
            self.session = session
            self.opening = True
            try:
                self.open(args)
            finally:
                self.opening = False
            return
        event = args.get("event")
        if (
            len(args) != 1
            or not isinstance(event, dict)
            or self.panel is None
            or event.get("view_id") != self.panel.id
            or not name(event.get("type"))
        ):
            raise Fault("invalid-call", "Expected an event for the attached view.")
        if event["type"] in ("submit", "validate"):
            field = "request_id" if event["type"] == "validate" else "submission_id"
            if not name(event.get(field)) or not isinstance(event.get("values"), dict):
                raise Fault("invalid-call", "Expected a form event with values.")
        if event["type"] == "validate":
            self.panel.validate(event)
        else:
            self.event(ViewEvent(event))
