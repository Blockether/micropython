# Run with the Vis MicroPython port. No command should run outside this fake gateway.
import os
import asyncio
import vis_process as sp


def raises(kind, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except kind as exc:
        return exc
    raise AssertionError(kind)


class Host:
    def __init__(self):
        self.calls = []
        self.pending = False
        self.exit = 0
        self.merged = "out\noops"
        self.handle = {"id": "task", "token": "secret"}

    def call(self, tool, args):
        self.calls.append((tool, args))
        if tool == "session.shell":
            return dict(self.handle, snapshot={"status": "running", "pid": 42})
        if tool == "session.shell_wait":
            assert args["handles"] == [self.handle]
            if self.pending:
                return {"finished": []}
            row = dict(
                status="finished",
                exit=self.exit,
                stdout="tail",
                stdout_omitted_chars=1,
                stderr="oops",
                out=self.merged,
            )
            return {"finished": [{"snapshot": row}]}
        assert tool == "session.shell_operation" and args["handle"] == self.handle
        if args["operation"] == "snapshot":
            snapshot = dict(
                pid=43,
                status="running",
                out="partial",
                waiting_for_input=True,
                uptime_ms=123,
                token="private",
            )
            if not self.pending:
                snapshot.update(
                    status="finished",
                    exit=self.exit,
                    stdout="tail",
                    stdout_omitted_chars=1,
                    stderr="error",
                    duration_ms=345,
                )
            return {"snapshot": snapshot}
        if args["operation"] == "read_bytes":
            options = args["options"]
            if options["stream"] == "out" and options["offset"] == 8:
                return dict(base64="", next=8, eof=True)
            assert options["offset"] == 0
            if self.pending:
                return dict(base64="", next=0, eof=False)
            if options["stream"] == "out":
                return dict(base64="b3V0Cm9vcHM=", next=8, eof=True)
            if options["stream"] == "stdout":
                return dict(base64="b3V0Cg==", next=4, eof=True)
            if self.exit == 2:
                return dict(base64="ZXJyb3I=", next=5, eof=True)
            return dict(base64="b29wcw==", next=4, eof=True)
        if args["operation"] == "logs":
            assert args["options"]["stream"] == "stdout"
            return "out\n"
        if args["operation"] == "cancel":
            self.pending = False
        else:
            assert args["operation"] == "send"


sp._bind(None)
assert "shell commands are off" in str(raises(RuntimeError, sp.run, "x", shell=True, env={}))
raises(RuntimeError, sp.getoutput, "x")
host = Host()
sp._bind(host.call)
raises(ValueError, sp.run, "x", env={"BAD=KEY": "value"})
raises(TypeError, sp.run, ["x"], shell=True)
raises(ValueError, sp.run, "x", stdout=sp.PIPE, capture_output=True)
assert not host.calls

sp.run("x", env={}, capture_output=True)
assert host.calls[0][1] == {"options": {"argv": ["x"], "inherit_env": False, "env": {}}}
host.calls.clear()

sp.run("x", start_new_session=True, capture_output=True)
assert host.calls[0][1] == {"options": {"argv": ["x"], "start_new_session": True}}
host.calls.clear()

# preexec_fn: known declarative callables become launch ops; others are refused.
# Check the Unix rules on every host. The Windows rules follow below.
import sys

sp._WINDOWS = False


class Module:
    pass


class Partial:
    def __init__(self, func, *args):
        self.func, self.args, self.keywords = func, args, {}


def fake(name, **attrs):
    module = Module()
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


real_os = sys.modules["os"]
fos = fake("os", setsid=lambda: 0, setpgrp=lambda: 0, umask=lambda m: 0, nice=lambda n: 0)
fres = fake("resource", setrlimit=lambda r, l: 0, RLIMIT_NOFILE=8, RLIMIT_CORE=4, RLIM_INFINITY=-1)
fsig = fake("signal", signal=lambda s, h: 0, SIG_DFL=0, SIG_IGN=1)
try:

    def launched(**kwargs):
        host.calls.clear()
        sp.run("x", capture_output=True, **kwargs)
        return host.calls[0][1]["options"]

    assert launched(preexec_fn=fos.setsid) == {"argv": ["x"], "start_new_session": True}
    assert launched(preexec_fn=fos.setpgrp)["launch_ops"] == [{"op": "setpgid"}]
    assert launched(preexec_fn=Partial(fos.umask, 0o27))["launch_ops"] == [
        {"op": "umask", "value": 0o27}
    ]
    assert launched(preexec_fn=Partial(fos.nice, 5))["launch_ops"] == [{"op": "nice", "value": 5}]
    assert launched(preexec_fn=Partial(fres.setrlimit, 8, (64, -1)))["launch_ops"] == [
        {"op": "setrlimit", "resource": "nofile", "soft": 64, "hard": None}
    ]
    assert launched(preexec_fn=Partial(fsig.signal, 13, fsig.SIG_DFL))["launch_ops"] == [
        {"op": "reset_signal", "signal": 13}
    ]
    assert launched(process_group=0, umask=0o22)["launch_ops"] == [
        {"op": "setpgid"},
        {"op": "umask", "value": 0o22},
    ]
    host.calls.clear()
    for bad in (
        lambda: 0,
        Partial(fsig.signal, 13, fsig.SIG_IGN),
        Partial(fos.nice, -1),
        Partial(fos.umask, 0o1000),
        Partial(fres.setrlimit, 99, (1, 1)),
    ):
        raises((ValueError, TypeError), sp.run, "x", preexec_fn=bad)
    raises(ValueError, sp.run, "x", process_group=7)
    assert not host.calls
finally:
    sys.modules["os"] = real_os
    for name in ("resource", "signal"):
        del sys.modules[name]

# pass_fds needs a descriptor channel; targets are sorted, unique and >= 3.
raises(ValueError, sp.run, "x", pass_fds=(5,))
for bad in ((2,), ("5",), tuple(range(3, 3 + 65))):
    raises((ValueError, TypeError), sp.run, "x", pass_fds=bad)
assert not host.calls
sent = []
sp._bind(host.call, None, sent.append)
sp.run("x", pass_fds=[7, 5, 7], capture_output=True)
assert sent == [[5, 7]]
assert host.calls[0][1] == {"options": {"argv": ["x"], "pass_fds": [5, 7]}}
sp._bind(host.call)
host.calls.clear()

# With VIS_FD_CHANNEL set, _bind sends through _vis.send_fds with a growing sequence.
real_vis = sys.modules.get("_vis")
channel = []
fake("_vis", send_fds=lambda fd, seq, fds: channel.append((fd, seq, list(fds))))
fake("os", getenv=lambda key, default=None: "9" if key == "VIS_FD_CHANNEL" else default)
try:
    sp._bind(host.call)
    sp.run("x", pass_fds=[6], capture_output=True)
    sp.run("x", pass_fds=(4, 3), capture_output=True)
    assert [(fd, fds) for fd, _, fds in channel] == [(9, [6]), (9, [3, 4])]
    assert 0 < channel[0][1] < channel[1][1] < 1 << 64
    assert host.calls[0][1] == {"options": {"argv": ["x"], "pass_fds": [6]}}
    fake("os", getenv=lambda key, default=None: default)
    sp._bind(host.call)
    raises(ValueError, sp.run, "x", pass_fds=(5,))
    assert len(channel) == 2
finally:
    sys.modules["os"] = real_os
    if real_vis is None:
        del sys.modules["_vis"]
    else:
        sys.modules["_vis"] = real_vis

# On Windows, creationflags and a STARTUPINFO handle_list become shell options;
# preexec_fn and pass_fds fail with CPython's Windows messages.


class StartupInfo:
    def __init__(self, handles, flags=0):
        self.dwFlags, self.wShowWindow = flags, 0
        self.hStdInput = self.hStdOutput = self.hStdError = None
        self.lpAttributeList = {"handle_list": handles}


sp._bind(host.call)
sp._WINDOWS = True
try:

    def launched(**kwargs):
        host.calls.clear()
        sp.run("x", capture_output=True, **kwargs)
        return host.calls[0][1]["options"]

    assert launched(creationflags=0x200) == {"argv": ["x"], "start_new_session": True}
    assert launched(creationflags=0x20) == {"argv": ["x"]}
    assert launched(creationflags=0x4000)["launch_ops"] == [{"op": "nice", "value": 10}]
    assert launched(creationflags=0x240) == {
        "argv": ["x"],
        "start_new_session": True,
        "launch_ops": [{"op": "nice", "value": 19}],
    }
    assert launched(startupinfo=StartupInfo([0x2C, 0x14, 0x2C])) == {
        "argv": ["x"],
        "pass_fds": [0x14, 0x2C],
    }
    assert launched(startupinfo=StartupInfo([])) == {"argv": ["x"]}
    host.calls.clear()
    for bad in (
        {"creationflags": 0x80},
        {"creationflags": 0x8000},
        {"creationflags": 0x4040},
        {"creationflags": 0x10},
        {"startupinfo": StartupInfo([4], 1)},
        {"startupinfo": StartupInfo([0])},
        {"startupinfo": StartupInfo(["4"])},
    ):
        error = raises(ValueError, sp.run, "x", **bad)
        assert str(error) == "Unsupported subprocess launch options", bad
    error = raises(ValueError, sp.run, "x", preexec_fn=lambda: 0)
    assert str(error) == "preexec_fn is not supported on Windows platforms"
    error = raises(ValueError, sp.run, "x", pass_fds=(3,))
    assert str(error) == "pass_fds not supported on Windows."
    assert not host.calls
finally:
    sp._WINDOWS = False

# Unix still refuses Windows launch options.
for bad in ({"creationflags": 0x200}, {"startupinfo": StartupInfo([4])}):
    raises(ValueError, sp.run, "x", **bad)
assert not host.calls
sp._bind(host.call)
host.calls.clear()

env = os.environ.copy()
env["VIS_TEST_SUBPROCESS_OVERRIDE"] = "value"
cmd = [b"x", "a; b"]
r = sp.run(cmd, input="abc", cwd=".", env=env, text=True, capture_output=True, check=True)
assert (r.args, r.returncode, r.stdout, r.stderr) == (cmd, 0, "out\n", "oops")
assert host.calls[0][1] == {
    "options": {
        "argv": ["x", "a; b"],
        "cwd": ".",
        "inherit_env": False,
        "env": env,
        "is_stdin_open": True,
    }
}
assert host.calls[1][1]["options"] == dict(is_enter=False, is_last=True, text="abc")
assert host.calls[2][1]["steerable"] and host.calls[2][1]["timeout"] == 10
assert sp.check_output("cmd", shell=True, stderr=sp.STDOUT) == b"out\noops"
assert host.calls[-3][1] == {"options": {"command": "cmd"}}

host.pending = True
with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL) as p:
    assert p.pid == 42 and p.poll() is None
    assert p.stdin.write(b"data") == 4
    err = raises(sp.TimeoutExpired, p.communicate, timeout=0)
    assert err.timeout == 0 and err.cmd == cmd and p.stdin.closed
    host.pending = False
    assert p.communicate() == (b"out\n", None)
    assert p.poll() == 0

host.pending = True
raises(sp.TimeoutExpired, sp.run, cmd, timeout=0, capture_output=True)
assert not host.pending
host.exit = 3
host.merged = "out\r\noops\n\n"
assert sp.getstatusoutput("cmd") == (3, "out\noops\n")
assert sp.getoutput("cmd") == "out\noops\n"
assert host.calls[-2][1] == {"options": {"command": "cmd"}}
host.merged = "out\noops"
assert sp.call(cmd, stdout=sp.DEVNULL, stderr=sp.DEVNULL) == 3
err = raises(sp.CalledProcessError, sp.check_output, cmd, stderr=sp.PIPE)
assert (err.returncode, err.output, err.stdout, err.stderr) == (3, b"out\n", b"out\n", b"oops")
raises(sp.CalledProcessError, sp.check_call, cmd, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


async def test_async():
    async def process(tool, args):
        await asyncio.sleep_ms(0)
        return host.call(tool, args)

    sp._bind(None, None)
    try:
        await asyncio.create_subprocess_shell("x")
    except RuntimeError:
        pass
    else:
        raise AssertionError("shell off")
    sp._bind(None, process)  # Async calls must not need the blocking bridge.
    count = len(host.calls)
    try:
        await asyncio.create_subprocess_exec("x", stdout=sp.STDOUT)
    except ValueError:
        assert len(host.calls) == count
    else:
        raise AssertionError("invalid stdout")
    host.exit = 0
    p = await asyncio.create_subprocess_shell(
        "x", start_new_session=True, stdout=sp.DEVNULL, stderr=sp.DEVNULL
    )
    assert host.calls[-1][1] == {"options": {"command": "x", "start_new_session": True}}
    assert await p.wait() == 0
    p = await asyncio.create_subprocess_exec("x", umask=0o77, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    assert host.calls[-1][1] == {
        "options": {"argv": ["x"], "launch_ops": [{"op": "umask", "value": 0o77}]}
    }
    assert await p.wait() == 0
    count = len(host.calls)
    try:
        await asyncio.create_subprocess_exec("x", preexec_fn=lambda: 0)
    except ValueError:
        assert len(host.calls) == count
    else:
        raise AssertionError("preexec_fn callable")
    host.pending = True
    p = await asyncio.create_subprocess_exec(
        "x", "a; b", stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE
    )
    assert p.pid == 42 and p.returncode is None
    p.stdin.write(b"a")
    await p.stdin.drain()
    host.pending = False
    assert await p.communicate(b"b") == (b"out\n", b"oops")
    assert await p.wait() == 0
    p = await asyncio.create_subprocess_shell(
        "x", stdout=asyncio.subprocess.PIPE, stderr=sp.STDOUT, env={b"ONLY": b"value"}
    )
    assert host.calls[-1][1] == {
        "options": {"command": "x", "inherit_env": False, "env": {"ONLY": "value"}}
    }
    assert await p.stdout.readline() == b"out\n"
    assert await p.stdout.read() == b"oops"
    host.pending = True
    p = await asyncio.create_subprocess_exec("x", stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    p.terminate()
    assert await p.wait() == 0 and not host.pending
    host.pending = True
    sp._bind(host.call, process)
    task = sp.run(cmd, capture_output=True)
    assert (await task.wait(0)).returncode is None
    host.pending = False
    assert (await task.wait()).stdout == b"out\n"

    host.pending = True
    task = sp.run(cmd, capture_output=True, check=True)
    assert (task.stdout, task.stderr) == ("", "")
    count = len(host.calls)
    for timeout in (-1, float("nan"), float("inf")):
        try:
            await task.wait(timeout)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid wait timeout")
    assert len(host.calls) == count
    assert await task.snapshot() == dict(
        pid=43, status="running", out="partial", waiting_for_input=True
    )
    assert task.pid == 43 and task.stdout == "partial" and task.facts()["duration_ms"] == 123
    await task.send(b"answer", eof=True)
    assert host.calls[-1][1]["options"] == dict(data={"base64": "YW5zd2Vy"}, is_last=True)
    host.pending = False
    host.exit = 2
    assert (await task.snapshot())["stdout"] == "tail"
    assert task.facts()["duration_ms"] == 345
    assert (task.returncode, task.stdout, task.stderr) == (2, b"out\n", b"error")
    count = len(host.calls)
    try:
        await task.wait()
    except sp.CalledProcessError as error:
        assert error.output == b"out\n" and error.returncode == 2
    else:
        raise AssertionError("check=True")
    assert len(host.calls) == count


asyncio.run(test_async())
