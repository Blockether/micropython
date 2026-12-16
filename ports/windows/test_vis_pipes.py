"""Run with CPython and the Vis interpreter path. No console required."""

from pathlib import Path
import subprocess
import sys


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
    assert result.stdout == "native threads unavailable\n", result.stdout

    data = bytes(range(256))
    result = subprocess.run([sys.argv[1], "-c", PROBE], input=data, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout == data, result.stdout
    assert result.stderr.strip() == b"guest", result.stderr
