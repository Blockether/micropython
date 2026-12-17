"""Drive the real SDK services fixture through the native worker pipes."""

import json
from pathlib import Path
import sys
import unittest

import test_native as wire


class Services(unittest.TestCase):
    send = wire.Protocol.send
    receive = wire.Protocol.receive
    request = wire.Protocol.request

    def setUp(self):
        wire.Protocol.setUp(self)
        wire.Protocol.start(self, (wire.EXAMPLE / "extension.py").read_text(), wire.SDK)
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["load", "save"]}})
        self.call = dict(
            wire.CALL,
            context={"session": {"id": "first"}, "has_attachment_store": True},
            target="save",
            arguments={"message": "abc"},
        )

    def exchange(self, service, payload, value=None, *, call="one", error=None):
        frame = self.receive()
        ident = frame.pop("id")
        self.assertEqual(frame, dict(op="host_call", call=call, service=service, payload=payload))
        reply = dict(error=error) if error else dict(value=value)
        self.proc.stdin.write(json.dumps(dict(reply, id=ident)).encode() + b"\n")

    def test_round_trip(self):
        save = self.send(self.call)
        self.exchange("state-update", {"values": {"message": "abc", "count": 0}})
        msg = dict(
            id="file1",
            filename="message.txt",
            media_type="text/plain",
            kind="text",
            audience="both",
            size=3,
        )
        notes = dict(msg, id="file2", filename="notes.txt")
        self.exchange(
            "attach",
            dict(
                base64="YWJj",
                filename="message.txt",
                audience="both",
                media_type_hint="text/plain",
            ),
            msg,
        )
        self.exchange("attach", dict(path="notes.txt", audience="both"), notes)
        self.exchange("setting", "enabled", True)
        self.exchange("env", "VIS_PACKAGE_LABEL", "shared")
        self.exchange("env", "VIS_PACKAGE_HIDDEN")
        self.exchange("attachment-get", ["file1", None], msg)
        self.exchange("attachment-read", ["file1", None], "YWJj")
        self.exchange("attachment-list", None, [msg, notes])
        self.exchange("attachment-read", ["file2", None], "eHl6")
        self.assertEqual(
            self.receive(),
            dict(
                id=save,
                value=dict(
                    enabled=True,
                    label="shared",
                    private="hidden",
                    bytes="abc",
                    session="first",
                    files=["message.txt", "notes.txt"],
                    source="xyz",
                ),
            ),
        )
        load = self.send(dict(self.call, call="two", target="load", arguments={}))
        self.exchange("state-pop", {"key": "message"}, "abc", call="two")
        self.exchange("state-items", None, [["count", 0]], call="two")
        self.exchange("state-clear", None, call="two")
        self.exchange("state-keys", None, [], call="two")
        self.assertEqual(
            self.receive(), dict(id=load, value=dict(message="abc", items=[["count", 0]], keys=[]))
        )

    def test_cancel_pending_service(self):
        ident = self.send(self.call)
        frame = self.receive()
        self.assertEqual(frame["op"], "host_call")
        self.assertEqual(self.request(dict(op="cancel", call="one")), {"value": None})
        cancelled = self.receive()
        self.assertEqual(cancelled["id"], ident)
        self.assertEqual(cancelled["error"]["code"], "cancelled")
        # A late reply must not be interpreted as another gateway request.
        self.proc.stdin.write(json.dumps(dict(id=frame["id"], value=None)).encode() + b"\n")
        self.assertEqual(self.request(dict(op="stop")), {"value": None})

    def test_wrong_service_id(self):
        ident = self.send(self.call)
        frame = self.receive()
        self.proc.stdin.write(json.dumps(dict(id=frame["id"] + 1, value=None)).encode() + b"\n")
        reply = self.receive()
        self.assertEqual(reply["id"], ident)
        self.assertEqual(reply["error"]["code"], "protocol-mismatch")

    def test_no_store(self):
        ident = self.send(dict(self.call, context={}))
        self.exchange("state-update", {"values": {"message": "abc", "count": 0}})
        reply = self.receive()
        self.assertEqual(reply["id"], ident)
        self.assertIn("attachment store", reply["error"]["message"])

    def test_host_error(self):
        ident = self.send(self.call)
        error = dict(code="permission-denied", message="Denied by host.")
        self.exchange("state-update", {"values": {"message": "abc", "count": 0}}, error=error)
        self.assertEqual(self.receive(), dict(id=ident, error=error))


if __name__ == "__main__":
    wire.ENGINE, wire.SDK, wire.EXAMPLE = (Path(arg).resolve() for arg in sys.argv[1:])
    unittest.main(argv=[sys.argv[0]])
