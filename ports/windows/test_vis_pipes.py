"""Run with CPython and the Vis interpreter path. No console required."""

import os
from pathlib import Path
import subprocess
import sys


ENV_PROBE = r"""
import os
key = "Vis_Win_Env_\u0142"
upper = "VIS_WIN_ENV_\u0141"
assert os.environ[key] == "allowed=\u2603"
assert os.environ.copy()[upper] == os.getenv(key)
assert "VIS_WIN_EXCLUDED" not in os.environ
assert not any(k.startswith("=") for k in os.environ)
os.environ[key] = ""
assert os.getenv(upper, "missing") == ""
assert dict(os.environ)[upper] == ""
os.environ[key] = "z" * 512
assert os.getenv(upper) == "z" * 512
os.putenv(upper, "\U0001f600")
assert os.environ[key] == "\U0001f600"
assert os.environ.copy()[upper] == os.getenv(key)
for name, value in ((key + "=x", "x"), (key + "\x00", "x"), (key, "x\x00")):
    try:
        os.putenv(name, value)
    except ValueError:
        pass
    else:
        raise AssertionError
assert os.getenv(key) == "\U0001f600"
os.unsetenv(key)
os.unsetenv(upper)
assert key not in os.environ and upper not in os.environ.copy()
assert os.getenv(key, "gone") == "gone"
os.environ[key] = "new"
del os.environ[upper]
assert os.getenv(key) is None
"""

PROBE = """
import _vis, sys, time
reader, writer = _vis.control_pipes()
source = open(reader, "rb")
sink = open(writer, "wb")
assert sys.stdin.read(1) == ""
print("guest")
while not _vis.ready(reader):
    time.sleep_ms(1)
sink.write(source.read(256))
while not _vis.ready(reader):
    time.sleep_ms(1)
assert not source.read(1)
"""

if __name__ == "__main__":
    probe = Path(__file__).with_name("test_threads.py")
    result = subprocess.run([sys.argv[1], probe], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "native threads ok\n", result.stdout

    if sys.platform == "win32":
        env = {k: os.environ[k] for k in ("SystemRoot", "PATH", "TEMP", "TMP") if k in os.environ}
        env["Vis_Win_Env_\u0142"] = "allowed=\u2603"
        result = subprocess.run(
            [sys.argv[1], "-c", ENV_PROBE], env=env, capture_output=True, timeout=10
        )
        assert result.returncode == 0, (result.stdout, result.stderr)

    data = bytes(range(256))
    result = subprocess.run(
        [sys.argv[1], "-c", PROBE], input=data, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == data, result.stdout
    assert result.stderr.strip() == b"guest", result.stderr
