"""Run with CPython and the path to the Unix MicroPython executable."""

import select
import subprocess
import sys
from pathlib import Path


def main(executable):
    # On macOS two processes can have the same main pthread ID. Keep the
    # first VM alive while the second collects roots from worker threads.
    holder = "import _thread; print('ready'); input()"
    with subprocess.Popen(
        [executable, "-c", holder], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as first:
        try:
            assert select.select([first.stdout], [], [], 10)[0], "VM startup timed out"
            assert first.stdout.readline().strip() == b"ready"
            script = Path(__file__).resolve().parents[2] / "tests/thread/thread_gc1.py"
            output = subprocess.check_output([executable, script], timeout=10)
            assert output.strip() == b"True", output
        finally:
            try:
                first.communicate(b"\n", timeout=5)
            except subprocess.TimeoutExpired:
                first.kill()
                raise


if __name__ == "__main__":
    main(sys.argv[1])
