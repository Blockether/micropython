"""Run with CPython and the Vis interpreter path."""

import json
from pathlib import Path
import subprocess
import sys
import threading


def evaluate(text):
    frames = [
        dict(id=1, op="hello", protocol_version=2, role="session", limits={"frame_bytes": 4096}),
        dict(id=2, op="configure", revision=1, context={}, tools=[]),
        dict(id=3, op="eval", revision=1, source=dict(text=text)),
        dict(id=4, op="shutdown"),
    ]
    with subprocess.Popen([sys.argv[1], str(Path(__file__).with_name("main.py"))],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as proc:
        timer = threading.Timer(5, proc.kill)
        timer.start()
        replies = []
        try:
            for frame in frames:
                print(json.dumps(frame), file=proc.stdin, flush=True)
                line = proc.stdout.readline()
                if not line:
                    break
                replies.append(json.loads(line))
            proc.wait()
            errors = proc.stderr.read()
        finally:
            timer.cancel()
        assert replies[0]["value"]["role"] == "session" and replies[1]["value"] == {}, errors
        return proc.returncode, replies[2:], errors


status, replies, errors = evaluate("""
import os, _vis
for fd in range(16):
    for opener in (open, os.VfsPosix('/').open):
        try:
            opener(fd, 'rb')
        except OSError:
            pass
        else:
            raise AssertionError(fd)
try:
    _vis.control_pipes()
except OSError:
    pass
else:
    raise AssertionError('second wire')
""")
assert status == 0 and replies[0]["value"]["status"] == "ok", (replies, errors)
assert replies[1] == dict(id=4, value={})

if sys.platform != "win32":
    status, replies, errors = evaluate("""
# Test only descriptor aliases. Ordinary files still pass through the jail.
for prefix in ('/dev/fd/', '/proc/self/fd/'):
    for fd in range(3, 16):
        try:
            stream = open(prefix + str(fd), 'rb')
        except OSError:
            continue
        stream.close()
        raise AssertionError(prefix + str(fd))
""")
    assert status == 0 and replies[0]["value"]["status"] == "ok", (replies, errors)

    status, replies, errors = evaluate("""
try:
    await asyncio.to_thread(print, 'worker')
except OSError:
    pass
else:
    raise AssertionError('worker output')
""")
    assert status == 0 and replies[0]["value"]["status"] == "ok", (replies, errors)
    assert replies[0]["value"]["last_seq"] == 0, replies

    status, replies, errors = evaluate("""
import _thread, time, sys
sys.atexit(lambda: sys.stderr.write('guest exit'))
_thread.start_new_thread(time.sleep, (30,))
""")
    assert status == 1 and not replies and 'guest exit' not in errors, (replies, errors)
