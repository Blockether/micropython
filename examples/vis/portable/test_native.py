"""Exercise the Unix pipes from CPython with a Vis-enabled MicroPython binary."""

import copy
import json
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest

ENGINE = EXAMPLE = SDK = FIXTURES = None
WORKER = Path(__file__).with_name("native.py").resolve()
HELLO = dict(op="hello", protocol_version=1, role="extension", limits={"frame_bytes": 8192})
CALL = dict(
    op="call", call="one", kind="tool", target="greet", arguments={"name": "Ada"}, context={}
)
SOURCE = """from blockether.vis import Extension
import asyncio, sys
print('diagnostic')
assert sys.stdin.read(1) == ''
ext = Extension()
@ext.tool
async def greet(name):
    if name == 'slow':
        await asyncio.sleep(10)
    if name == 'huge':
        return '👋' * 2500
    if name == 'wrong':
        return 42
    return name
"""


class Protocol(unittest.TestCase):
    def setUp(self):
        if ENGINE is None:
            self.skipTest("Run with a Vis-enabled MicroPython and the greeter path.")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve()
        self.manifest = json.loads((Path(EXAMPLE) / "vis-extension.json").read_bytes())
        self.bind = dict(
            op="bind",
            declaration=self.manifest,
            implementation="extension.py",
            prepared={},
            package_dir=str(self.path),
        )
        self.seq = 0

    def start(self, source=SOURCE, sdk=None):
        (self.path / "extension.py").write_text(source)
        (self.path / "vis-extension.json").write_text(json.dumps(self.manifest))
        self.timeout = 20 if sdk else 3
        self.proc = subprocess.Popen(
            [ENGINE, "-X", "heapsize=64m", WORKER, "--gateway"] + (["--sdk", sdk] if sdk else []),
            cwd=self.path,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        self.addCleanup(self.proc.communicate)
        self.addCleanup(self.proc.kill)
        self.assertEqual(self.request(HELLO)["value"]["capabilities"], ["discover"])

    def send(self, frame):
        self.seq += 1
        self.proc.stdin.write(json.dumps(dict(frame, id=self.seq)).encode() + b"\n")
        return self.seq

    def receive(self):
        self.assertTrue(
            select.select([self.proc.stdout], [], [], self.timeout)[0], "worker timeout"
        )
        return json.loads(self.proc.stdout.readline())

    def request(self, frame):
        ident = self.send(frame)
        response = self.receive()
        self.assertEqual(response.pop("id"), ident)
        return response

    def test_micropython_entry(self):
        self.manifest["implementations"] = {"micropython": "extension.py"}
        self.start()
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Ada"})

    def test_shared_entry(self):
        self.manifest["implementations"]["micropython"] = "extension.py"
        self.start()
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greet"]}})

    def test_different_entries(self):
        self.manifest["implementations"]["micropython"] = "other.py"
        self.start()
        self.assertEqual(self.request(self.bind)["error"]["code"], "unsupported")

    def test_inventory(self):
        self.manifest["tools"] = [
            dict(
                id="quantity",
                parameters=[dict(name="part", type="string", required=True)],
                result={"type": "integer"},
            ),
            dict(
                id="available",
                parameters=[
                    dict(name="count", type="integer", required=True),
                    dict(name="enabled", type="boolean", required=True),
                ],
                result={"type": "boolean"},
            ),
        ]
        self.start("""from blockether.vis import Extension

ext = Extension()

@ext.tool
def quantity(part: str) -> int:
    return {"gear": 12}.get(part, 0)

@ext.tool(name="available")
async def check(count, enabled):
    return enabled and count > 0
""")
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["available", "quantity"]}})
        for part, count in [("gear", 12), ("spring", 0)]:
            frame = dict(CALL, target="quantity", arguments={"part": part})
            self.assertEqual(self.request(frame), {"value": count})
        for count, enabled in [
            (1, True),
            (0, True),
            (1, False),
            (True, True),
            (1, 1),
            ("1", False),
        ]:
            frame = dict(CALL, target="available", arguments=dict(count=count, enabled=enabled))
            reply = self.request(frame)
            if type(count) is int and type(enabled) is bool:
                self.assertIs(reply["value"], enabled and count > 0)
            else:
                self.assertEqual(reply["error"]["code"], "extension-error")

    def test_bool_is_not_integer_result(self):
        self.manifest["tools"][0]["result"] = {"type": "integer"}
        self.start(SOURCE.replace("return name", "return True"))
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL)["error"]["code"], "extension-error")

    def test_control_and_cancel(self):
        self.start()
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greet"]}})
        slow = self.send(dict(CALL, arguments={"name": "slow"}))
        self.assertEqual(self.request(CALL)["error"]["code"], "busy")
        self.assertEqual(self.request(dict(CALL, call="two")), {"value": "Ada"})
        cancel = self.send(dict(op="cancel", call="one"))
        replies = [self.receive(), self.receive()]
        results = {r["id"]: r for r in replies}
        self.assertIsNone(results[cancel]["value"])
        self.assertEqual(results[slow]["error"]["code"], "cancelled")
        self.assertEqual(self.request(CALL), {"value": "Ada"})
        self.assertEqual(self.request({"op": "stop"}), {"value": None})
        self.assertEqual(self.proc.wait(3), 0)
        self.assertIn(b"diagnostic", self.proc.stderr.read())

    def test_limits_and_types(self):
        self.start()
        self.request(self.bind)
        for arg, code in [("huge", "frame-limit"), ("wrong", "extension-error")]:
            reply = self.request(dict(CALL, arguments={"name": arg}))
            self.assertEqual(reply["error"]["code"], code)
        self.assertEqual(
            self.request(dict(CALL, arguments={"name": "x" * 5000}))["value"], "x" * 5000
        )
        self.send(dict(CALL, arguments={"name": "x" * 8200}))
        self.assertNotEqual(self.proc.wait(3), 0)
        self.assertEqual(self.proc.stdout.read(), b"")

    def test_no_execution_before_review(self):
        self.start()
        altered = copy.deepcopy(self.manifest)
        altered["tools"][0]["parameters"][0]["required"] = 1
        result = self.request(dict(self.bind, declaration=altered))
        self.assertEqual(result["error"]["code"], "invalid-declaration")
        for path in ("relative", str(self.path) + "/../other", str(self.path) + "\0"):
            reply = self.request(dict(self.bind, package_dir=path))
            self.assertEqual(reply["error"]["code"], "invalid-entry")
        self.request({"op": "stop"})
        self.assertEqual(self.proc.wait(3), 0)
        self.assertNotIn(b"diagnostic", self.proc.stderr.read())

    def test_duplicate_parameter(self):
        parameters = self.manifest["tools"][0]["parameters"]
        parameters.append(parameters[0])
        self.start()
        self.assertEqual(self.request(self.bind)["error"]["code"], "unsupported")

    def test_extra_handler(self):
        self.start(SOURCE + "\n@ext.tool\nasync def extra(): return 'oops'\n")
        self.assertEqual(self.request(self.bind)["error"]["code"], "missing-tool")

    def test_invalid_id(self):
        self.start()
        self.proc.stdin.write(b'{"id":true,"op":"stop"}\n')
        self.assertNotEqual(self.proc.wait(3), 0)
        self.assertEqual(self.proc.stdout.read(), b"")

    def test_unsupported_dependencies(self):
        (self.path / "requirements.lock").write_text("native-wheel==1")
        self.start()
        self.assertEqual(self.request(self.bind)["error"]["code"], "unsupported")
        self.assertEqual(self.request(CALL)["error"]["code"], "unsupported")

    def test_nested_sources(self):
        (self.path / "pyproject.toml").write_text('[tool.vis]\nsource_paths = ["src"]\n')
        pkg = self.path / "src" / "greetings"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("from .formatting import greet_name")
        (pkg / "formatting.py").write_text("def greet_name(name): return 'Hello ' + name")
        source = "from greetings import greet_name\n" + SOURCE.replace(
            "return name", "return greet_name(name)"
        )
        self.start(source)
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Hello Ada"})
        (pkg / "bad.mpy").write_bytes(b"")
        self.start(source)
        self.assertEqual(self.request(self.bind)["error"]["code"], "unsupported")
        (pkg / "bad.mpy").unlink()
        (pkg / "linked.py").symlink_to(self.path / "extension.py")
        self.start(source)
        self.assertEqual(self.request(self.bind)["error"]["code"], "unsupported")

    def loose(self, sdk=None):
        entry = "hello.py"
        self.start(sdk=sdk)
        (self.path / "vis-extension.json").unlink()
        declaration = dict(
            self.manifest, implementations={"micropython": entry}, runtime="micropython"
        )
        metadata = dict(self.manifest)
        del metadata["implementations"]
        (self.path / entry).write_text(
            SOURCE.replace("Extension()", "Extension(declaration=%r)" % metadata)
        )
        source = self.path / "original"
        source.mkdir(exist_ok=True)
        (source / entry).write_text("raise AssertionError()")
        discover = dict(
            op="discover", package_dir=str(self.path), entry=entry, source_dir=str(source)
        )
        bind = dict(
            self.bind,
            origin="discovered",
            implementation=entry,
            declaration=declaration,
            source_dir=str(source),
            access_requests=True,
        )
        return discover, bind

    def test_discover(self):
        discover, bind = self.loose()
        self.assertIn("error", self.request(dict(discover, entry="../hello.py")))
        self.assertEqual(self.request(discover), {"value": {"declaration": bind["declaration"]}})
        self.assertIn("error", self.request(CALL))
        self.assertIn("error", self.request(discover))
        self.assertIn("error", self.request(self.bind))
        self.assertEqual(self.request(bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Ada"})

    def test_fresh_discovered_bind(self):
        _, bind = self.loose()
        self.assertEqual(self.request(bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Ada"})

    def test_changed_discovery(self):
        _, bind = self.loose()
        bind["declaration"]["name"] = "other"
        self.assertEqual(self.request(bind)["error"]["code"], "discovery-changed")
        self.assertIn("error", self.request(CALL))

    def test_discovery_rejects_dependencies(self):
        discover, bind = self.loose()
        (Path(bind["source_dir"]) / "requirements.lock").touch()
        self.assertEqual(self.request(discover)["error"]["code"], "unsupported")

    def test_discovery_rejects_packaged_source(self):
        discover, bind = self.loose()
        (Path(bind["source_dir"]) / "vis-extension.json").write_text("{}")
        self.assertIn("error", self.request(discover))

    def test_discovery_rejects_wrong_contract(self):
        self.manifest["contract_version"] = True
        discover, _ = self.loose()
        self.assertEqual(self.request(discover)["error"]["code"], "unsupported")

    def test_discovery_rejects_permissions(self):
        self.manifest["permissions"] = {"env": ["TOKEN"]}
        discover, _ = self.loose()
        self.assertEqual(self.request(discover)["error"]["code"], "unsupported")

    def test_discovery_requires_explicit_declaration(self):
        self.start()
        (self.path / "vis-extension.json").unlink()
        discover = dict(op="discover", package_dir=str(self.path), entry="extension.py")
        self.assertEqual(self.request(discover)["error"]["code"], "unsupported")

    def grouped_greeter(self, sdk):
        if FIXTURES is None:
            self.skipTest("Supply the runtime fixtures path.")
        fixture = FIXTURES / "sdk-greeter"
        shutil.copytree(fixture, self.path, dirs_exist_ok=True)
        self.manifest = json.loads((fixture / "vis-extension.json").read_bytes())
        self.bind["declaration"] = self.manifest
        self.start((fixture / "extension.py").read_text(), sdk)
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greetings.greet"]}})
        call = dict(CALL, target="greetings.greet")
        for extra, expected in [
            ({}, "Hello, Ada!"),
            ({"prefix": None, "suffix": []}, "Ada"),
            ({"suffix": ["?", "!"]}, "Hello, Ada?!"),
        ]:
            reply = self.request(dict(call, arguments=dict(name="Ada", **extra)))
            attrs = {"text": expected, "length": len(expected)}
            value = {"__vis_object__": "Greeting", "__vis_attrs__": attrs} if sdk else attrs
            self.assertEqual(reply, {"value": value})
        for args in [
            {},
            {"name": "bad-result"},
            {"name": "Ada", "suffix": "!"},
            {"name": "Ada", "prefix": False},
            {"name": "Ada", "extra": 1},
        ]:
            self.assertEqual(
                self.request(dict(call, arguments=args))["error"]["code"], "extension-error"
            )

    def test_host_packages_fail_closed(self):
        if FIXTURES is None:
            self.skipTest("Supply the runtime fixtures path.")
        for package in ("sdk-async", "sdk-services", "sdk-view"):
            with self.subTest(package=package):
                fixture = FIXTURES / package
                self.manifest = json.loads((fixture / "vis-extension.json").read_bytes())
                self.bind["declaration"] = self.manifest
                self.start((fixture / "extension.py").read_text())
                self.assertEqual(self.request(self.bind)["error"]["code"], "unsupported")
                self.assertEqual(self.request(CALL)["error"]["code"], "unsupported")

    def test_missing_sdk_fails_closed(self):
        result = subprocess.run(
            [ENGINE, "-X", "heapsize=64m", WORKER, "--gateway", "--sdk", self.path / "absent"],
            cwd=self.path,
            input=b'{"id":1,"op":"stop"}\n',
            capture_output=True,
            timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")

    def test_sdk_discover(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        discover, bind = self.loose(SDK)
        origin = Path(bind["source_dir"])
        (origin / "pyproject.toml").write_text('[tool.vis]\nsource_paths = ["src"]\n')
        (origin / "src").mkdir()
        (origin / "src" / "support.py").write_text("def hello(name): return 'Hi ' + name")
        entry = self.path / discover["entry"]
        entry.write_text(
            "from support import hello\n"
            + entry.read_text().replace("return name", "return hello(name)")
        )
        self.assertEqual(self.request(discover), {"value": {"declaration": bind["declaration"]}})
        self.assertEqual(self.request(bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Hi Ada"})

    def test_sdk_fresh_discovered_bind(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        _, bind = self.loose(SDK)
        self.assertEqual(self.request(bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Ada"})

    def test_sdk_discovered_bind_rejects_permissions(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        self.manifest["permissions"] = {"env": ["TOKEN"]}
        _, bind = self.loose(SDK)
        self.assertEqual(self.request(bind)["error"]["code"], "unsupported")

    def test_sdk_async_nested(self):
        if SDK is None or FIXTURES is None:
            self.skipTest("Supply the SDK and runtime fixtures paths.")
        fixture = FIXTURES / "sdk-async"
        self.manifest = json.loads((fixture / "vis-extension.json").read_bytes())
        self.bind["declaration"] = self.manifest
        self.start((fixture / "extension.py").read_text(), SDK)
        self.assertEqual(
            self.request(self.bind), {"value": {"bound": ["deferred", "inner", "outer", "task"]}}
        )

        def host(call, service, payload):
            frame = self.receive()
            ident = frame.pop("id")
            self.assertEqual(
                frame, dict(op="host_call", call=call, service=service, payload=payload)
            )
            return ident

        def reply(ident, value=None):
            self.proc.stdin.write(json.dumps(dict(id=ident, value=value)).encode() + b"\n")

        call = dict(CALL, target="outer", arguments={}, context={"session": {"id": "S"}})
        outer = self.send(call)
        reply(host("one", "state-set", {"key": "label", "value": "before"}))
        nested = host("one", "tool-call", ["asyncpkg/inner", [], {}])
        inner = self.send(dict(call, call="two", target="inner"))
        reply(host("two", "state-get", {"key": "label"}), "before")
        reply(host("two", "state-set", {"key": "label", "value": "after"}))
        self.assertEqual(self.receive(), dict(id=inner, value="before"))
        reply(nested, "before")
        reply(host("one", "state-get", {"key": "label"}), "after")
        self.assertEqual(
            self.receive(), dict(id=outer, value=dict(nested="before", after="after"))
        )

        outer = self.send(call)
        reply(host("one", "state-set", {"key": "label", "value": "before"}))
        nested = host("one", "tool-call", ["asyncpkg/inner", [], {}])
        self.assertEqual(self.request(dict(op="cancel", call="one")), {"value": None})
        cancelled = self.receive()
        self.assertEqual(cancelled["id"], outer)
        self.assertEqual(cancelled["error"]["code"], "cancelled")
        reply(nested, "late")
        self.assertEqual(self.request(dict(op="stop")), {"value": None})

    def test_group_portable(self):
        self.grouped_greeter(None)

    def test_group_sdk(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        self.grouped_greeter(SDK)

    def test_sdk_greeter(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        self.start((EXAMPLE / "extension.py").read_text(), SDK)
        self.assertEqual(self.request(self.bind), {"value": {"bound": ["greet"]}})
        self.assertEqual(self.request(CALL), {"value": "Hello, Ada!"})

    def test_sdk_rejects_bad_signature(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        self.start(SOURCE.replace("greet(name)", "greet(wrong)"), SDK)
        error = self.request(self.bind)["error"]
        self.assertEqual(error["code"], "extension-error")
        self.assertIn("expected parameter", error["message"])

    def test_sdk_missing_import(self):
        if SDK is None:
            self.skipTest("Supply the SDK source path.")
        self.manifest["implementations"] = {"micropython": "extension.py"}
        self.start("import absent_vis_dependency\n" + SOURCE, SDK)
        error = self.request(self.bind)["error"]
        self.assertIn("absent_vis_dependency", error["message"])
        self.assertEqual(self.request(CALL)["error"]["code"], "unsupported")


if __name__ == "__main__":
    ENGINE, EXAMPLE = map(Path.resolve, map(Path, sys.argv[1:3]))
    if len(sys.argv) == 5:
        FIXTURES = Path(sys.argv[4]).resolve()
    if len(sys.argv) >= 4 and sys.argv[3] != "-":
        SDK = Path(sys.argv[3]).resolve()
    unittest.main(argv=[sys.argv[0]])
