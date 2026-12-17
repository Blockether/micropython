"""Synchronous subprocess API over the Vis gateway's supervised shell tasks."""

import asyncio
import binascii
import io
import math
import os
import sys
import time

PIPE = -1
STDOUT = -2
DEVNULL = -3
_DEFAULT = object()
_call = _call_async = None
_OFF = "vis sandbox: shell commands are off in this session"


def _bind(process, process_async=None):
    global _call, _call_async
    _call, _call_async = process, process_async


async def _async(tool, **args):
    if _call_async is None:
        raise RuntimeError(_OFF)
    return await _call_async(tool, args)


def _host(tool, **args):
    if _call is None:
        raise RuntimeError(_OFF)
    return _call(tool, args)


class SubprocessError(Exception):
    pass


class CalledProcessError(SubprocessError):
    def __init__(self, returncode, cmd, output=None, stderr=None):
        self.returncode = returncode
        self.cmd = cmd
        self.stdout = self.output = output
        self.stderr = stderr

    def __str__(self):
        return "Command %r returned non-zero exit status %s." % (self.cmd, self.returncode)


class TimeoutExpired(SubprocessError):
    def __init__(self, cmd, timeout, output=None, stderr=None):
        self.cmd = cmd
        self.timeout = timeout
        self.stdout = self.output = output
        self.stderr = stderr

    def __str__(self):
        return "Command %r timed out after %s seconds" % (self.cmd, self.timeout)


class CompletedProcess:
    def __init__(self, args, returncode, stdout=None, stderr=None):
        self.args = args
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    def check_returncode(self):
        if self.returncode:
            raise CalledProcessError(self.returncode, self.args, self.stdout, self.stderr)


def _path(value):
    if hasattr(value, "__fspath__"):
        value = value.__fspath__()
    if isinstance(value, bytes):
        return value.decode()
    if not isinstance(value, str):
        raise TypeError("expected a string, bytes or path-like object")
    return value


def _options(args, shell, cwd, env, stdin):
    single = isinstance(args, (str, bytes)) or hasattr(args, "__fspath__")
    if shell:
        if not single:
            raise TypeError("Use a command string with shell=True")
        options = {"command": _path(args)}
    else:
        words = [_path(args)] if single else [_path(arg) for arg in args]
        if not words or not words[0]:
            raise ValueError("A program name is required")
        options = {"argv": words}
    if cwd is not None:
        options["cwd"] = _path(cwd)
    if env is not None:
        requested = {_path(k): _path(v) for k, v in env.items()}
        if sys.platform in ("win32", "windows"):
            requested = {k.upper(): v for k, v in requested.items()}
        inherited = os.environ.copy()
        if not requested or any(k not in requested for k in inherited):
            raise ValueError("Vis subprocesses cannot remove inherited variables. "
                             "Use env=None or start with os.environ.copy() and set overrides.")
        changed = {k: v for k, v in requested.items() if inherited.get(k) != v}
        if changed:
            options["env"] = changed
    if stdin == PIPE:
        options["is_stdin_open"] = True
    elif hasattr(stdin, "read"):
        data = stdin.read()
        if isinstance(data, str) and data not in ("tty", "null"):
            options["stdin"] = data
        else:
            raw = data.encode() if isinstance(data, str) else data
            options["stdin"] = {"base64": binascii.b2a_base64(raw).strip().decode()}
    elif stdin not in (None, DEVNULL):
        raise ValueError("Unsupported subprocess stdin")
    return options


class _Pipe:
    def __init__(self, process):
        self.process = process
        self.closed = False

    def _check(self):
        if self.closed:
            raise ValueError("I/O operation on closed file")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class _Input(_Pipe):
    def send(self, data, last):
        self._check()
        p = self.process
        if p.text_mode:
            if not isinstance(data, str):
                raise TypeError("expected text input")
        else:
            data = bytes(memoryview(data)).decode("utf-8", "replace")
        if last:
            self.closed = True
        if p.returncode is None:
            try:
                p._operation("send", text=data, is_enter=False, is_last=last)
                return
            except Exception:
                if p.poll() is None:
                    raise
        if data and not last:
            raise OSError("shell task stdin is closed")

    def write(self, data):
        self.send(data, False)
        return len(data)

    def flush(self):
        self._check()

    def close(self):
        if not self.closed:
            self.send("" if self.process.text_mode else b"", True)


class _Output(_Pipe):
    def close(self):
        self.closed = True

    def read(self, size=-1):
        self._check()
        self.process.wait()
        return self.data.read(size)

    def readline(self, size=-1):
        self._check()
        self.process.wait()
        return self.data.readline(size)

    def __iter__(self):
        while True:
            line = self.readline()
            if not line:
                return
            yield line


class _Process:
    def _setup(self, args, stdin, stdout, stderr, writer, reader):
        for sink in (stdout, stderr):
            if sink not in (None, PIPE, STDOUT, DEVNULL) and not hasattr(sink, "write"):
                raise ValueError("Unsupported subprocess output")
        if stdout == STDOUT:
            raise ValueError("STDOUT is only valid for stderr")
        self.args = args
        self.returncode = self.pid = None
        self.stdin = writer(self) if stdin == PIPE else None
        self.stdout = reader(self) if stdout == PIPE else None
        self.stderr = reader(self) if stderr == PIPE else None
        self._streams = [("out" if stderr == STDOUT else "stdout", stdout, self.stdout)]
        if stderr != STDOUT:
            self._streams.append(("stderr", stderr, self.stderr))

    def _started(self, started):
        self._handle = {"id": started["id"]}
        if started.get("token"):
            self._handle["token"] = started["token"]
        self._snapshot = started.get("snapshot") or {}
        self.pid = self._snapshot.get("pid")

    def _logs_needed(self, snapshot):
        for name, sink, _ in self._streams:
            if sink != DEVNULL and (snapshot.get(name + "_omitted_chars") or (
                name == "out" and snapshot.get("is_eof") is False
            )):
                yield name

    async def _op_async(self, operation, **options):
        return await _async("session.shell_operation", handle=self._handle,
                            operation=operation, options=options)

    async def _settle_async(self, snapshot):
        self._snapshot = snapshot
        self.pid = snapshot.get("pid") or self.pid
        if self.returncode is not None or snapshot.get("status") in (None, "running", "starting"):
            return
        # Keep the gateway's bounded snapshot separate from the complete logs.
        output = snapshot.copy()
        for name in self._logs_needed(snapshot):
            output[name] = await self._op_async("logs", stream=name, offset=0, max_pages=1000000)
        self._deliver(output)

    async def _wait_async(self, timeout=None, **options):
        remaining = timeout
        while self.returncode is None:
            await self._settle_async(self._snapshot)
            if self.returncode is not None:
                break
            start = time.ticks_ms()
            step = 600 if remaining is None else min(600, max(0, remaining))
            reply = await _async("session.shell_wait", handles=[self._handle], timeout=step,
                                 **options)
            if reply.get("finished"):
                self._snapshot = reply["finished"][0]["snapshot"]
                continue
            if reply.get("steered"):
                break
            if remaining is not None:
                remaining -= time.ticks_diff(time.ticks_ms(), start) / 1000
                if remaining <= 0 or step < 600:
                    break
        return self.returncode

    def _deliver(self, snapshot):
        code = snapshot.get("exit")
        self.returncode = code if isinstance(code, int) else -9
        for name, sink, pipe in self._streams:
            if sink == DEVNULL:
                continue
            data = snapshot.get(name) or ""
            if pipe is not None:
                if self.text_mode:
                    pipe.data = io.StringIO(data.replace("\r\n", "\n").replace("\r", "\n"))
                else:
                    pipe.data = io.BytesIO(data.encode())
            elif data and sink is None:
                (sys.stderr if name == "stderr" else sys.stdout).write(data)
            elif data:
                try:
                    sink.write(data.encode())
                except TypeError:
                    sink.write(data)


class Popen(_Process):
    def __init__(self, args, bufsize=-1, executable=None, stdin=None, stdout=None, stderr=None,
                 preexec_fn=None, close_fds=True, shell=False, cwd=None, env=None,
                 universal_newlines=None, *, text=None, encoding=None, errors=None):
        if _call is None:
            raise RuntimeError(_OFF)
        if executable is not None or preexec_fn is not None or not close_fds:
            raise ValueError("Unsupported subprocess launch options")
        if encoding and encoding.lower().replace("-", "") != "utf8":
            raise ValueError("Vis shell streams use UTF-8")
        self.text_mode = bool(text or universal_newlines or encoding or errors)
        self.encoding = encoding or "utf-8"
        self.errors = errors or "strict"
        self._setup(args, stdin, stdout, stderr, _Input, _Output)
        self._started(_host("session.shell", options=_options(args, shell, cwd, env, stdin)))
        self._settle(self._snapshot)

    def _operation(self, operation, **options):
        return _host("session.shell_operation", handle=self._handle, operation=operation,
                     options=options)

    def _settle(self, snapshot):
        self.pid = snapshot.get("pid") or self.pid
        if snapshot.get("status") in (None, "running", "starting"):
            return
        for name in self._logs_needed(snapshot):
            snapshot[name] = self._operation("logs", stream=name, offset=0, max_pages=1000000)
        self._deliver(snapshot)

    def _wait_once(self, timeout, **options):
        try:
            reply = _host("session.shell_wait", handles=[self._handle], timeout=timeout, **options)
        except BaseException:
            try:
                self.kill()
            finally:
                self.returncode = -9
            raise
        for row in reply.get("finished") or []:
            self._settle(row.get("snapshot") or {})

    def wait(self, timeout=None):
        remaining = timeout
        while self.returncode is None:
            start = time.ticks_ms()
            self._wait_once(600 if remaining is None else min(600, max(0, remaining)))
            if remaining is not None:
                remaining -= time.ticks_diff(time.ticks_ms(), start) / 1000
                if remaining <= 0 and self.returncode is None:
                    raise TimeoutExpired(self.args, timeout)
        return self.returncode

    def poll(self):
        if self.returncode is None:
            self._wait_once(0)
        return self.returncode

    def _feed(self, data):
        if data is not None:
            if self.stdin is None or self.stdin.closed:
                raise ValueError("stdin is not open")
            self.stdin.send(data, True)
        elif self.stdin is not None:
            self.stdin.close()

    def communicate(self, input=None, timeout=None):
        self._feed(input)
        self.wait(timeout)
        return tuple(pipe.read() if pipe is not None else None for pipe in (self.stdout, self.stderr))

    def kill(self):
        if self.returncode is None:
            if self.stdin is not None:
                self.stdin.closed = True
            self._operation("cancel")

    terminate = kill

    def send_signal(self, signal):
        self.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        for pipe in (self.stdout, self.stderr, self.stdin):
            if pipe is not None:
                pipe.close()
        self.wait()


class ShellTask:
    """A steerable run yielded before exit. Resume with await task.wait()."""

    def __init__(self, process, check):
        self._process = process
        self._check = check
        self._result = None
        self.id = process._handle["id"]

    @property
    def pid(self):
        return self._process.pid

    @property
    def returncode(self):
        return self._process.returncode

    def _finish(self):
        if self.returncode is not None and self._result is None:
            self._result = _complete(self._process, None, False)

    async def wait(self, timeout=None):
        if timeout is not None and (not math.isfinite(timeout) or timeout < 0):
            raise ValueError("Wait must be nonnegative and finite, or None")
        if await self._process._wait_async(timeout, steerable=True) is None:
            return self
        self._finish()
        if self._check:
            self._result.check_returncode()
        return self

    @property
    def stdout(self):
        if self._result is not None:
            return self._result.stdout
        snapshot = self._process._snapshot
        return snapshot.get("stdout", snapshot.get("out", ""))

    @property
    def stderr(self):
        if self._result is not None:
            return self._result.stderr
        return self._process._snapshot.get("stderr", "")

    async def snapshot(self):
        row = await self._process._op_async("snapshot")
        snapshot = row["snapshot"]
        await self._process._settle_async(snapshot)
        self._finish()
        keys = ("status", "pid", "exit", "stdout", "stderr", "out", "waiting_for_input",
                "note", "timed_out", "timeout_secs")
        return {key: snapshot[key] for key in keys if key in snapshot}

    async def send(self, text, *, eof=False):
        if not isinstance(text, str):
            text = bytes(text).decode("utf-8", "replace")
        await self._process._op_async("send", text=text, is_enter=False, is_last=eof)

    def facts(self):
        snapshot = self._process._snapshot
        return dict(status=snapshot.get("status"), pid=self.pid, exit=self.returncode,
                    duration_ms=snapshot.get("duration_ms") or snapshot.get("uptime_ms"),
                    timed_out=snapshot.get("timed_out"), note=snapshot.get("note"),
                    stdout=self.stdout, stderr=self.stderr)

    async def cancel(self):
        return await self._process._op_async("cancel")

    async def logs(self, stream="out", *, offset=0):
        return await self._process._op_async("logs", stream=stream, offset=offset, max_pages=1000000)


def _complete(process, timeout, check):
    stdout, stderr = process.communicate(timeout=timeout)
    result = CompletedProcess(process.args, process.returncode, stdout, stderr)
    if check:
        result.check_returncode()
    return result


def run(*popenargs, input=None, capture_output=False, timeout=_DEFAULT, check=False, **kwargs):
    if input is not None:
        if kwargs.get("stdin") is not None:
            raise ValueError("stdin and input cannot both be used")
        kwargs["stdin"] = PIPE
    if capture_output:
        if kwargs.get("stdout") is not None or kwargs.get("stderr") is not None:
            raise ValueError("stdout and stderr cannot be used with capture_output")
        kwargs.update(stdout=PIPE, stderr=PIPE)
    p = Popen(*popenargs, **kwargs)
    try:
        p._feed(input)
        if timeout is _DEFAULT:
            if p.returncode is None:
                p._wait_once(10, steerable=True)
                if p.returncode is None:
                    return ShellTask(p, check)
            timeout = None
        return _complete(p, timeout, check)
    except TimeoutExpired as exc:
        p.kill()
        exc.output, exc.stderr = p.communicate()
        exc.stdout = exc.output
        raise
    except BaseException:
        p.kill()
        raise


def call(*popenargs, timeout=None, **kwargs):
    with Popen(*popenargs, **kwargs) as p:
        try:
            return p.wait(timeout)
        except BaseException:
            p.kill()
            raise


def check_call(*popenargs, **kwargs):
    code = call(*popenargs, **kwargs)
    if code:
        raise CalledProcessError(code, popenargs[0] if popenargs else kwargs["args"])
    return code


def check_output(*popenargs, timeout=None, **kwargs):
    if "stdout" in kwargs or "check" in kwargs:
        raise ValueError("stdout and check are not allowed with check_output")
    if "input" in kwargs and kwargs["input"] is None:
        text = any(kwargs.get(k) for k in ("text", "encoding", "errors", "universal_newlines"))
        kwargs["input"] = "" if text else b""
    return run(*popenargs, stdout=PIPE, timeout=timeout, check=True, **kwargs).stdout


def getstatusoutput(cmd, *, encoding=None, errors=None):
    result = run(cmd, shell=True, stdout=PIPE, stderr=STDOUT, timeout=None,
                 text=True, encoding=encoding, errors=errors)
    output = result.stdout
    return result.returncode, output[:-1] if output.endswith("\n") else output


def getoutput(cmd, *, encoding=None, errors=None):
    return getstatusoutput(cmd, encoding=encoding, errors=errors)[1]


class _AsyncInput:
    def __init__(self, process):
        self.process = process
        self._closed = False
        self._pending = None

    def _queue(self, data, last):
        previous = self._pending
        text = bytes(memoryview(data)).decode("utf-8", "replace")

        async def send():
            if previous is not None:
                await previous
            if self.process.returncode is None:
                await self.process._op_async("send", text=text, is_enter=False, is_last=last)

        self._closed = last
        self._pending = asyncio.create_task(send())

    def write(self, data):
        if self._closed:
            raise OSError("shell task stdin is closed")
        if data:
            self._queue(data, False)

    def writelines(self, lines):
        self.write(b"".join(lines))

    def _finish(self, data=b""):
        if not self._closed:
            self._queue(data, True)

    def close(self):
        self._finish()

    write_eof = close

    def is_closing(self):
        return self._closed

    def can_write_eof(self):
        return True

    async def drain(self):
        if self._pending is not None:
            await self._pending

    wait_closed = drain


class _AsyncOutput:
    def __init__(self, process):
        self.process = process

    async def read(self, n=-1):
        await self.process.wait()
        return self.data.read(n)

    async def readline(self):
        await self.process.wait()
        return self.data.readline()


class Process(_Process):
    text_mode = False

    def __init__(self, args, stdin, stdout, stderr):
        self._setup(args, stdin, stdout, stderr, _AsyncInput, _AsyncOutput)
        self._stopping = None
        self._done = asyncio.Event()
        self._error = None

    def _start(self, started):
        self._started(started)
        self._completion = asyncio.create_task(self._finish())

    async def _finish(self):
        try:
            await self._wait_async()
        except BaseException as error:
            self._error = error
        finally:
            self._done.set()

    async def wait(self):
        if self._stopping is not None:
            await self._stopping
        # Cancelling one waiter must not cancel the shared completion task.
        await self._done.wait()
        if self._error is not None:
            raise self._error
        return self.returncode

    async def communicate(self, input=None):
        if self.stdin is not None:
            self.stdin._finish(input if input is not None else b"")
            await self.stdin.wait_closed()
        await self.wait()
        out = await self.stdout.read() if self.stdout is not None else None
        err = await self.stderr.read() if self.stderr is not None else None
        return out, err

    def kill(self):
        if self.returncode is None and self._stopping is None:
            self._stopping = asyncio.create_task(self._op_async("cancel"))

    terminate = kill

    def send_signal(self, signal):
        self.kill()


async def _create_async(args, stdin, stdout, stderr, limit, *, shell, cwd=None, env=None):
    if _call_async is None:
        raise RuntimeError(_OFF)
    if limit <= 0:
        raise ValueError("Limit cannot be <= 0")
    options = _options(args, shell, cwd, env, stdin)
    process = Process(args, stdin, stdout, stderr)
    process._start(await _async("session.shell", options=options))
    return process


async def create_subprocess_exec(program, *args, stdin=None, stdout=None, stderr=None,
                                 limit=65536, **kwargs):
    return await _create_async((program,) + args, stdin, stdout, stderr, limit,
                               shell=False, **kwargs)


async def create_subprocess_shell(cmd, stdin=None, stdout=None, stderr=None, limit=65536, **kwargs):
    return await _create_async(cmd, stdin, stdout, stderr, limit, shell=True, **kwargs)


asyncio.create_subprocess_exec = create_subprocess_exec
asyncio.create_subprocess_shell = create_subprocess_shell
asyncio.subprocess = sys.modules["asyncio.subprocess"] = sys.modules[__name__]
