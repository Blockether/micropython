"""Run with CPython and the path to the native Vis interpreter."""

from pathlib import Path
import subprocess
import sys
import threading
import unittest

from test_interrupt import receive, send


class Drain(unittest.TestCase):
    def setUp(self):
        proc = subprocess.Popen(
            [exe, "-X", "heapsize=32m", str(Path(__file__).with_name("main.py"))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.proc = proc
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stdin.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        timer = threading.Timer(5, proc.kill)
        timer.start()
        self.addCleanup(timer.cancel)
        send(
            proc,
            id=1,
            op="hello",
            protocol_version=2,
            role="session",
            limits={"frame_bytes": 4096},
        )
        assert receive(proc)["value"]["role"] == "session"
        send(proc, id=2, op="configure", revision=1, context={}, tools=[])
        assert receive(proc)["value"] == {}

    def evaluate(self, code, interrupt=False):
        proc = self.proc
        send(proc, id=3, op="eval", revision=1, source=dict(text=code))
        if interrupt:
            assert receive(proc)["text"] == "ready\n"
            send(proc, id=4, op="interrupt", eval=3, reason="user")
            assert receive(proc) == dict(id=4, value="accepted")
        reply = receive(proc)["value"]
        assert reply["status"] == ("interrupted" if interrupt else "ok") and reply["reusable"], (
            reply
        )
        send(proc, id=5, op="eval", revision=1, source=dict(text="assert finished"))
        reply = receive(proc)["value"]
        assert reply["status"] == "ok", reply
        send(proc, id=6, op="shutdown")
        assert receive(proc)["value"] == {}
        assert proc.wait() == 0

    def test_completed_results(self):
        self.evaluate("""
import gc
async def allocate():
    return bytearray(512 * 1024)
keep = asyncio.create_task(allocate())
await keep
for i in range(80):
    await asyncio.create_task(allocate())
    gc.collect()
finished = len(await keep) == 512 * 1024
""")

    def test_cancelled_thread(self):
        self.evaluate(WORKER + "task.cancel()")

    def test_interrupt_during_drain(self):
        self.evaluate(WORKER + "task.cancel()\nprint('ready')", interrupt=True)

    def test_interrupt_thread(self):
        self.evaluate(WORKER + "print('ready')\nawait task", interrupt=True)


WORKER = """
import time
finished = []
def work():
    time.sleep_ms(150)
    finished.append(True)
task = asyncio.create_task(asyncio.to_thread(work))
await asyncio.sleep_ms(5)
"""

if __name__ == "__main__":
    exe = sys.argv.pop(1)
    unittest.main()
