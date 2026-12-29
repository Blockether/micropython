"""Synchronous subprocess API over the Vis gateway's supervised shell tasks."""

import asyncio
import binascii
import io
import math
import sys
import time

PIPE = -1
STDOUT = -2
DEVNULL = -3
_DEFAULT = object()
_call = _call_async = None
_OFF = "vis sandbox: shell commands are off in this session"


_send_fds = None
_RLIMITS = ("as", "core", "cpu", "data", "fsize", "memlock", "nofile", "nproc", "stack")
_MAX_FDS = 64
_MAX_OPS = 16
_WINDOWS = sys.platform == "win32"
_SHELL = "powershell" if _WINDOWS else "bash"
_UNSUPPORTED = "Unsupported subprocess launch options"
_NEW_PROCESS_GROUP = 0x200
# Windows priority classes; a shell task can only lower priority, so only these map to nice.
_PRIORITY_NICE = {0x20: None, 0x4000: 10, 0x40: 19}
_PRIORITY_CLASSES = (0x20, 0x4000, 0x40, 0x8000, 0x80, 0x100)


_fd_seq = 0


def _bind(process, process_async=None, send_fds=None):
    global _call, _call_async, _send_fds
    if send_fds is None and (process is not None or process_async is not None):
        send_fds = _fd_channel()
    _call, _call_async, _send_fds = process, process_async, send_fds


def _fd_channel():
    """Return a sender over the gateway's VIS_FD_CHANNEL socket, or None without one."""
    try:
        import os
        import _vis

        channel = os.getenv("VIS_FD_CHANNEL")
        send = _vis.send_fds
    except (ImportError, AttributeError):
        return None
    if not channel:
        return None
    channel = int(channel)

    def send_fds(fds):
        # The gateway refuses a sequence that does not grow. Start from the
        # clock so a restarted runtime on the same channel still moves forward.
        global _fd_seq
        now = time.time_ns() if hasattr(time, "time_ns") else 0
        _fd_seq = max(_fd_seq + 1, now)
        send(channel, _fd_seq, fds)

    return send_fds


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
        value = value.decode()
    if not isinstance(value, str):
        raise TypeError("expected a string, bytes or path-like object")
    if "\0" in value:
        raise ValueError("embedded null byte")
    return value


def _base64(raw):
    # MicroPython's Python encoder grows an integer across the entire input.
    # Split on triples so only the last block can contain padding.
    return b"".join(
        binascii.b2a_base64(raw[i : i + 768]).strip() for i in range(0, len(raw), 768)
    ).decode()


def _options(args, shell, cwd, env, stdin, start_new_session):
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
    if start_new_session:
        options["start_new_session"] = True
    if cwd is not None:
        options["cwd"] = _path(cwd)
    if env is not None:
        requested = {_path(k): _path(v) for k, v in env.items()}
        if sys.platform in ("win32", "windows"):
            requested = {k.upper(): v for k, v in requested.items()}
        if any("=" in key[1:] for key in requested):
            raise ValueError("illegal environment variable name")
        options["inherit_env"] = False
        options["env"] = requested
    if stdin == PIPE:
        options["is_stdin_open"] = True
    elif hasattr(stdin, "read"):
        data = stdin.read()
        if isinstance(data, str) and data not in ("tty", "null"):
            options["stdin"] = data
        else:
            raw = data.encode() if isinstance(data, str) else data
            options["stdin"] = {"base64": _base64(raw)}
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


def _send_options(data, last):
    if isinstance(data, str):
        yield dict(text=data, is_enter=False, is_last=last)
        return
    raw = data if isinstance(data, bytes) else bytes(memoryview(data))
    # Leave room for both the base64 and the JSON envelope on small heaps.
    size = 16384
    for start in range(0, len(raw) or int(last), size):
        chunk = raw[start : start + size]
        encoded = _base64(chunk)
        yield dict(data={"base64": encoded}, is_last=last and start + len(chunk) == len(raw))


class _Input(_Pipe):
    def send(self, data, last):
        self._check()
        p = self.process
        if p.text_mode != isinstance(data, str):
            raise TypeError("expected text input" if p.text_mode else "expected binary input")
        if last:
            self.closed = True
        if p.returncode is None:
            try:
                for options in _send_options(data, last):
                    p._operation("send", **options)
                return
            except Exception:
                if p.poll() is None:
                    raise
        if data and not last:
            raise OSError("shell task stdin is closed")

    def write(self, data):
        self.send(data, False)
        return len(data)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        self._check()

    def close(self):
        if not self.closed:
            self.send("" if self.process.text_mode else b"", True)


class _Reader(_Pipe):
    def __init__(self, process):
        super().__init__(process)
        self.data = "" if process.text_mode else b""
        self.pos = 0

    def close(self):
        self.closed = True

    def _update(self, data, final):
        # Snapshots/logs cover the stream from offset zero. Keep the read cursor
        # across updates and final delivery, in characters for text and bytes otherwise.
        if self.process.text_mode:
            if not final and data.endswith("\r"):
                data = data[:-1]  # The LF may arrive in the next snapshot.
            self.data = data.replace("\r\n", "\n").replace("\r", "\n")
        else:
            self.data = data.encode()

    def _take(self, size, line, short=False):
        start = self.pos
        end = len(self.data)
        ready = self.process.returncode is not None or (short and start < end)
        if size is not None and size >= 0 and start + size <= end:
            end = start + size
            ready = True
        if line:
            newline = self.data.find("\n" if self.process.text_mode else b"\n", start, end)
            if newline >= 0:
                end = newline + 1
                ready = True
        if ready:
            self.pos = end
            value = self.data[start:end]
            return bytes(value) if isinstance(value, bytearray) else value


class _Output(_Reader):
    def _read(self, size, line):
        self._check()
        p = self.process
        if not line and (size is None or size < 0):
            p.wait()
        while True:
            data = self._take(size, line)
            if data is not None:
                return data
            if self.name in p._raw:
                if not p._read_page(self.name):
                    p._wait_once(0.05)
                continue
            snapshot = p._operation("snapshot")["snapshot"]
            p._settle(snapshot)
            if p.returncode is None:
                self._update(p._stream(snapshot, self.name), False)
                data = self._take(size, line)
                if data is not None:
                    return data
                p._wait_once(0.05)

    def read(self, size=-1):
        return self._read(size, False)

    def readline(self, size=-1):
        return self._read(size, True)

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

        self._raw = {}
        for name, sink, pipe in self._streams:
            if not self.text_mode and sink not in (None, DEVNULL):
                self._raw[name] = bytearray()
            if pipe is not None:
                pipe.name = name
                if name in self._raw:
                    pipe.data = self._raw[name]

    def _append_page(self, name, offset, page):
        buf = self._raw[name]
        # An async reader and the completion task may request the same page.
        if offset != len(buf):
            return True
        # Limit the decoder's temporary list of single-byte objects.
        encoded = page["base64"]
        chunk = b"".join(
            binascii.a2b_base64(encoded[i : i + 1024].encode())
            for i in range(0, len(encoded), 1024)
        )
        if page["next"] != offset + len(chunk):
            raise SubprocessError("invalid shell stream offset")
        buf.extend(chunk)
        return bool(chunk) and not page["eof"]

    def _started(self, started):
        self._handle = {"id": started["id"]}
        if started.get("token"):
            self._handle["token"] = started["token"]
        self._snapshot = started.get("snapshot") or {}
        self.pid = self._snapshot.get("pid")

    def _logs_needed(self, snapshot):
        for name, sink, _ in self._streams:
            if (
                name not in self._raw
                and sink != DEVNULL
                and (
                    snapshot.get(name + "_omitted_chars")
                    or (name == "out" and snapshot.get("is_eof") is False)
                )
            ):
                yield name

    async def _op_async(self, operation, **options):
        return await _async(
            _SHELL + "_operation", handle=self._handle, operation=operation, options=options
        )

    async def _read_page_async(self, name):
        offset = len(self._raw[name])
        page = await self._op_async("read_bytes", stream=name, offset=offset)
        return self._append_page(name, offset, page)

    async def _settle_async(self, snapshot):
        self._snapshot = snapshot
        self.pid = snapshot.get("pid") or self.pid
        if self.returncode is not None or snapshot.get("status") in (None, "running", "starting"):
            return
        # Keep the gateway's bounded snapshot separate from the complete logs.
        for name in self._raw:
            while await self._read_page_async(name):
                pass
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
            reply = await _async(
                _SHELL + "_wait", handles=[self._handle], timeout=step, **options
            )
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
            if name in self._raw:
                if pipe is None:
                    data = bytes(self._raw[name])
                    try:
                        sink.write(data)
                    except TypeError:
                        sink.write(data.decode("utf-8", "replace"))
                continue
            data = snapshot.get(name) or ""
            if pipe is not None:
                pipe._update(data, True)
            elif data and sink is None:
                (sys.stderr if name == "stderr" else sys.stdout).write(data)
            elif data:
                try:
                    sink.write(data.encode())
                except TypeError:
                    sink.write(data)


def _handle_list(info):
    """Return the sorted handle values of a STARTUPINFO that sets only handle_list."""
    attributes = getattr(info, "lpAttributeList", None) or {}
    if (
        getattr(info, "dwFlags", 0)
        or getattr(info, "wShowWindow", 0)
        or getattr(info, "hStdInput", None) is not None
        or getattr(info, "hStdOutput", None) is not None
        or getattr(info, "hStdError", None) is not None
        or not isinstance(attributes, dict)
        or [key for key in attributes if key != "handle_list"]
    ):
        raise ValueError(_UNSUPPORTED)
    handles = set()
    for handle in attributes.get("handle_list") or ():
        if type(handle) is not int or isinstance(handle, bool) or handle < 1:
            raise ValueError(_UNSUPPORTED)
        handles.add(handle)
    if len(handles) > _MAX_FDS:
        raise ValueError(_UNSUPPORTED)
    return sorted(handles)


def _windows_launch(flags, info):
    """Map Windows creationflags and a handle_list to launch ops and shell options."""
    if type(flags) is not int or isinstance(flags, bool):
        raise ValueError(_UNSUPPORTED)
    priority = [flag for flag in _PRIORITY_CLASSES if flags & flag]
    rest = flags & ~(_NEW_PROCESS_GROUP | sum(_PRIORITY_CLASSES))
    if rest or len(priority) > 1 or (priority and priority[0] not in _PRIORITY_NICE):
        raise ValueError(_UNSUPPORTED)
    ops, extra = [], {}
    if flags & _NEW_PROCESS_GROUP:
        extra["start_new_session"] = True
    if priority and _PRIORITY_NICE[priority[0]]:
        ops.append({"op": "nice", "value": _PRIORITY_NICE[priority[0]]})
    handles = [] if info is None else _handle_list(info)
    if handles:
        extra["pass_fds"] = handles
    return ops, extra


def _launch_defaults(
    *,
    pass_fds=(),
    restore_signals=True,
    creationflags=0,
    startupinfo=None,
    group=None,
    extra_groups=None,
    user=None,
    umask=-1,
    pipesize=-1,
    process_group=None,
):
    """Refuse options a shell task cannot honour; return launch ops, pass_fds, extra options."""
    if _WINDOWS and pass_fds:
        raise ValueError("pass_fds not supported on Windows.")
    ops, extra = [], {}
    if _WINDOWS:
        ops, extra = _windows_launch(creationflags, startupinfo)
        creationflags, startupinfo = 0, None
    if (
        not restore_signals
        or creationflags
        or startupinfo is not None
        or group is not None
        or extra_groups is not None
        or user is not None
        or pipesize != -1
        or process_group not in (None, -1, 0)
    ):
        raise ValueError(_UNSUPPORTED)
    if process_group == 0:
        ops.append({"op": "setpgid"})
    if umask != -1:
        ops.append(_umask_op(umask))
    return ops, _pass_fds(pass_fds), extra


def _int(value, low, high, what):
    if type(value) is not int or isinstance(value, bool):
        raise TypeError(what + " must be an integer")
    if not low <= value <= high:
        raise ValueError(what + " out of range")
    return value


def _umask_op(mask):
    return {"op": "umask", "value": _int(mask, 0, 0o777, "umask")}


def _pass_fds(fds):
    targets = sorted(set(_int(fd, 3, 0x7FFFFFFF, "pass_fds entry") for fd in fds))
    if len(targets) > _MAX_FDS:
        raise ValueError("pass_fds allows at most %d descriptors" % _MAX_FDS)
    return targets


def _is(module, name, value):
    found = sys.modules.get(module)
    return found is not None and hasattr(found, name) and getattr(found, name) is value


def _limit(value):
    if value is None or value == -1 or _is("resource", "RLIM_INFINITY", value):
        return None
    return _int(value, 0, (1 << 63) - 1, "rlimit")


def _rlimit_op(resource, limits):
    names = sys.modules.get("resource")
    name = None
    for candidate in _RLIMITS:
        key = "RLIMIT_" + candidate.upper()
        if names is not None and hasattr(names, key) and getattr(names, key) == resource:
            name = candidate
    if name is None:
        raise ValueError("Unsupported rlimit resource")
    soft, hard = limits
    return {"op": "setrlimit", "resource": name, "soft": _limit(soft), "hard": _limit(hard)}


def _preexec(fn):
    """Translate a known declarative preexec_fn into (start_new_session, launch ops)."""
    if fn is None:
        return False, []
    if _WINDOWS:
        raise ValueError("preexec_fn is not supported on Windows platforms")
    if _is("os", "setsid", fn):
        return True, []
    if _is("os", "setpgrp", fn):
        return False, [{"op": "setpgid"}]
    func = getattr(fn, "func", None)
    args = tuple(getattr(fn, "args", None) or ())
    if func is not None and not getattr(fn, "keywords", None):
        if _is("os", "umask", func) and len(args) == 1:
            return False, [_umask_op(args[0])]
        if _is("os", "nice", func) and len(args) == 1:
            return False, [{"op": "nice", "value": _int(args[0], 1, 19, "nice increment")}]
        if _is("resource", "setrlimit", func) and len(args) == 2:
            return False, [_rlimit_op(args[0], args[1])]
        if _is("signal", "signal", func) and len(args) == 2 and _is("signal", "SIG_DFL", args[1]):
            return False, [{"op": "reset_signal", "signal": _int(int(args[0]), 1, 64, "signal")}]
    raise ValueError(
        "Unsupported preexec_fn: use os.setsid, os.setpgrp or functools.partial "
        "of os.umask, os.nice, resource.setrlimit or signal.signal(sig, SIG_DFL)"
    )


def _launch(options, launch, preexec_fn):
    """Add declarative launch ops and pass_fds to shell options; return descriptors to send."""
    ops, fds, extra = _launch_defaults(**launch)
    options.update(extra)
    new_session, more = _preexec(preexec_fn)
    ops += more
    if len(ops) > _MAX_OPS:
        raise ValueError("Too many launch operations")
    if new_session:
        options["start_new_session"] = True
    if ops:
        options["launch_ops"] = ops
    if fds:
        if _send_fds is None:
            raise ValueError("pass_fds is not supported: this runtime cannot send descriptors")
        options["pass_fds"] = fds
    return fds


def _signal_task(process, sig):
    if sig == 0:
        return
    if sig not in (9, 15):
        raise ValueError("Vis shell tasks support only termination signals")
    process.kill()


class Popen(_Process):
    def __init__(
        self,
        args,
        bufsize=-1,
        executable=None,
        stdin=None,
        stdout=None,
        stderr=None,
        preexec_fn=None,
        close_fds=True,
        shell=False,
        cwd=None,
        env=None,
        universal_newlines=None,
        *,
        text=None,
        encoding=None,
        errors=None,
        start_new_session=False,
        **launch,
    ):
        extra = {}
        fds = _launch(extra, launch, preexec_fn)
        if _call is None:
            raise RuntimeError(_OFF)
        if executable is not None or not close_fds:
            raise ValueError("Unsupported subprocess launch options")
        if bufsize is not None and not isinstance(bufsize, int):
            raise TypeError("bufsize must be an integer")
        if (
            text is not None
            and universal_newlines is not None
            and bool(text) != bool(universal_newlines)
        ):
            raise SubprocessError("text and universal_newlines disagree")
        if encoding and encoding.lower().replace("-", "") != "utf8":
            raise ValueError("Vis shell streams use UTF-8")
        self.text_mode = bool(text or universal_newlines or encoding or errors)
        self.encoding = encoding or "utf-8"
        self.errors = errors or "strict"
        self._setup(args, stdin, stdout, stderr, _Input, _Output)
        options = _options(args, shell, cwd, env, stdin, start_new_session)
        options.update(extra)
        if fds:
            _send_fds(fds)
        self._started(_host(_SHELL, options=options))
        self._settle(self._snapshot)

    def _operation(self, operation, **options):
        return _host(
            _SHELL + "_operation", handle=self._handle, operation=operation, options=options
        )

    def _read_page(self, name):
        offset = len(self._raw[name])
        page = self._operation("read_bytes", stream=name, offset=offset)
        return self._append_page(name, offset, page)

    def _drain_raw(self, name):
        while self._read_page(name):
            pass

    def _stream(self, snapshot, name):
        if name in self._logs_needed(snapshot):
            return self._operation("logs", stream=name, offset=0, max_pages=1000000)
        return snapshot.get(name) or ""

    def _settle(self, snapshot):
        self.pid = snapshot.get("pid") or self.pid
        if snapshot.get("status") in (None, "running", "starting"):
            return
        for name in self._raw:
            self._drain_raw(name)
        for name in self._logs_needed(snapshot):
            snapshot[name] = self._operation("logs", stream=name, offset=0, max_pages=1000000)
        self._deliver(snapshot)

    def _wait_once(self, timeout, **options):
        try:
            reply = _host(_SHELL + "_wait", handles=[self._handle], timeout=timeout, **options)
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
        try:
            self.wait(timeout)
        except TimeoutExpired as exc:
            # Timeouts expose raw bytes even in text mode. Don't move the
            # cursors: communicate() may be retried after the child exits.
            if self.stdout is not None or self.stderr is not None:
                snapshot = self._operation("snapshot")["snapshot"]
                for name, _, pipe in self._streams:
                    if pipe is not None:
                        if name in self._raw:
                            self._drain_raw(name)
                            partial = bytes(self._raw[name]) or None
                        else:
                            partial = self._stream(snapshot, name).encode() or None
                        if pipe is self.stdout:
                            exc.output = exc.stdout = partial
                        else:
                            exc.stderr = partial
            raise
        return tuple(
            pipe.read() if pipe is not None else None for pipe in (self.stdout, self.stderr)
        )

    def kill(self):
        if self.returncode is None:
            if self.stdin is not None:
                self.stdin.closed = True
            self._operation("cancel")

    terminate = kill

    def send_signal(self, sig):
        _signal_task(self, sig)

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
        keys = (
            "status",
            "pid",
            "exit",
            "stdout",
            "stderr",
            "out",
            "waiting_for_input",
            "note",
            "timed_out",
            "timeout_secs",
        )
        return {key: snapshot[key] for key in keys if key in snapshot}

    async def send(self, text, *, eof=False):
        for options in _send_options(text, eof):
            await self._process._op_async("send", **options)

    def facts(self):
        snapshot = self._process._snapshot
        return dict(
            status=snapshot.get("status"),
            pid=self.pid,
            exit=self.returncode,
            duration_ms=snapshot.get("duration_ms") or snapshot.get("uptime_ms"),
            timed_out=snapshot.get("timed_out"),
            note=snapshot.get("note"),
            stdout=self.stdout,
            stderr=self.stderr,
        )

    async def cancel(self):
        return await self._process._op_async("cancel")

    async def logs(self, stream="out", *, offset=0):
        return await self._process._op_async(
            "logs", stream=stream, offset=offset, max_pages=1000000
        )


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
        # Send binary input at launch when no interactive pipe is needed.
        if isinstance(input, (bytes, bytearray, memoryview)) and not any(
            kwargs.get(k) for k in ("text", "encoding", "errors", "universal_newlines")
        ):
            kwargs["stdin"] = io.BytesIO(bytes(input))
            input = None
        else:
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
    except TimeoutExpired:
        p.kill()
        p.wait()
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
    result = run(
        cmd,
        shell=True,
        stdout=PIPE,
        stderr=STDOUT,
        timeout=None,
        text=True,
        encoding=encoding,
        errors=errors,
    )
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
        raw = data if isinstance(data, bytes) else bytes(memoryview(data))

        async def send():
            if previous is not None:
                await previous
            if self.process.returncode is None:
                for options in _send_options(raw, last):
                    await self.process._op_async("send", **options)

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


class _AsyncOutput(_Reader):
    async def _read_async(self, n, line):
        p = self.process
        if n < 0 and not line:
            await p.wait()
        while True:
            data = self._take(n, line, not line)
            if data is not None:
                return data
            if p._error is not None:
                raise p._error
            if self.name in p._raw:
                if not await p._read_page_async(self.name) and p.returncode is None:
                    await asyncio.sleep_ms(50)
                continue
            snapshot = (await p._op_async("snapshot"))["snapshot"]
            if snapshot.get("status") not in (None, "running", "starting"):
                await p.wait()
                continue
            if self.name in p._logs_needed(snapshot):
                text = await p._op_async("logs", stream=self.name, offset=0, max_pages=1000000)
            else:
                text = snapshot.get(self.name) or ""
            # Completion can deliver the final logs during either await.
            if p.returncode is None:
                self._update(text, False)
                data = self._take(n, line, not line)
                if data is not None:
                    return data
                await asyncio.sleep_ms(50)

    async def read(self, n=-1):
        return await self._read_async(n, False)

    async def readline(self):
        return await self._read_async(-1, True)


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

    def send_signal(self, sig):
        _signal_task(self, sig)


async def _create_async(
    args,
    stdin,
    stdout,
    stderr,
    limit,
    *,
    shell,
    cwd=None,
    env=None,
    start_new_session=False,
    preexec_fn=None,
    **launch,
):
    extra = {}
    fds = _launch(extra, launch, preexec_fn)
    if _call_async is None:
        raise RuntimeError(_OFF)
    if limit <= 0:
        raise ValueError("Limit cannot be <= 0")
    options = _options(args, shell, cwd, env, stdin, start_new_session)
    options.update(extra)
    if fds:
        _send_fds(fds)
    process = Process(args, stdin, stdout, stderr)
    process._start(await _async(_SHELL, options=options))
    return process


async def create_subprocess_exec(
    program, *args, stdin=None, stdout=None, stderr=None, limit=65536, **kwargs
):
    return await _create_async(
        (program,) + args, stdin, stdout, stderr, limit, shell=False, **kwargs
    )


async def create_subprocess_shell(
    cmd, stdin=None, stdout=None, stderr=None, limit=65536, **kwargs
):
    return await _create_async(cmd, stdin, stdout, stderr, limit, shell=True, **kwargs)


asyncio.create_subprocess_exec = create_subprocess_exec
asyncio.create_subprocess_shell = create_subprocess_shell
asyncio.subprocess = sys.modules["asyncio.subprocess"] = sys.modules[__name__]
