"""Run the unchanged sdk-view fixture over the Unix extension protocol."""

from pathlib import Path
import sys
import unittest

import test_native as wire
import test_services


OPEN = dict(
    op="open",
    validators=["note"],
    hooks={"reload": "apps/review"},
    on_event="review_action",
    view=dict(
        title="Review",
        key="review",
        session_id="S",
        placement="attachment",
        nodes=[
            dict(type="plaintext", name="note", label="Note"),
            dict(type="plaintext", name="confirm", label="Repeat the note"),
            dict(type="button", id="send", label="Send", action="submit", is_disabled=False),
        ],
    ),
)


class Views(unittest.TestCase):
    send = wire.Protocol.send
    receive = wire.Protocol.receive
    request = wire.Protocol.request
    exchange = test_services.Services.exchange

    def setUp(self):
        wire.Protocol.setUp(self)
        wire.Protocol.start(self, (wire.EXAMPLE / "extension.py").read_text(), wire.SDK)
        self.assertEqual(
            self.request(self.bind),
            {"value": {"bound": ["app_actions/review_action", "apps/review", "status"]}},
        )
        self.open = dict(
            wire.CALL,
            context={"session": {"id": "S"}},
            kind="callback",
            target="apps/review",
            arguments={"key": "review", "session_id": "S"},
        )

    def attach(self, view_id):
        ident = self.send(self.open)
        self.exchange("live", OPEN, dict(view_id=view_id, is_open=True))
        self.assertEqual(self.receive(), dict(id=ident, value=None))

    def event(self, **fields):
        return dict(self.open, target="app_actions/review_action", arguments={"event": fields})

    def test_round_trip(self):
        self.attach("V")
        for confirm, errors in [("b", {"note": "The notes must match."}), ("a", {})]:
            ident = self.send(
                self.event(
                    type="validate",
                    view_id="V",
                    request_id="req",
                    values=dict(note="a", confirm=confirm),
                )
            )
            self.exchange(
                "live", dict(op="validated", view_id="V", request_id="req", errors=errors), {}
            )
            self.assertEqual(self.receive(), dict(id=ident, value=None))
        ident = self.send(
            self.event(
                type="submit", view_id="V", submission_id="sub", values=dict(note="a", confirm="a")
            )
        )
        self.exchange("state-set", dict(key="last", value="a"))
        self.exchange(
            "live", dict(op="submission", view_id="V", submission_id="sub", status="answered"), {}
        )
        self.assertEqual(self.receive(), dict(id=ident, value=None))
        ident = self.send(dict(self.open, kind="tool", target="status", arguments={}))
        self.exchange("state-get", {"key": "last"}, "a")
        self.assertEqual(self.receive(), dict(id=ident, value=dict(last="a", view_id="V")))

    def test_reject_bad_event_and_failed_open(self):
        ident = self.send(self.open)
        error = dict(code="permission-denied", message="Denied by host.")
        self.exchange("live", OPEN, error=error)
        self.assertEqual(self.receive(), dict(id=ident, error=error))
        action = self.event(type="submit", view_id="V", submission_id="sub", values={"note": "a"})
        self.assertIn("error", self.request(action))
        self.attach("V")
        for frame in [
            self.event(type="validate", view_id="V", values={}),
            self.event(type="submit", view_id="V", values={}),
            self.event(type="submit", view_id="V", submission_id="sub", values=[]),
        ]:
            self.assertIn("error", self.request(frame))

    def test_reject_stale_or_wrong_owner(self):
        self.attach("V")
        action = self.event(type="submit", view_id="V", submission_id="sub", values={"note": "a"})
        for frame in [
            dict(action, context={"session": {"id": "other"}}),
            dict(action, kind="tool"),
            dict(action, target="view_event"),
            dict(self.open, arguments={"key": "other"}),
        ]:
            self.assertIn("error", self.request(frame))
        self.attach("new")
        self.assertIn("error", self.request(action))


if __name__ == "__main__":
    wire.ENGINE, wire.SDK, wire.EXAMPLE = (Path(arg).resolve() for arg in sys.argv[1:])
    unittest.main(argv=[sys.argv[0]])
