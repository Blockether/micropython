"""Run with CPython and the path to the native Vis interpreter."""

import sys
import unittest

import test_drain
from test_interrupt import receive, send


class TaskLifetime(unittest.TestCase):
    setUp = test_drain.Drain.setUp

    def block(self, text):
        send(self.proc, id=3, op="eval", revision=1, source=dict(text=text))
        reply = receive(self.proc)["value"]
        self.assertEqual(reply["status"], "ok", reply)
        self.assertTrue(reply["reusable"])

    def test_temporary_allocations_trigger_collection(self):
        self.block("""
import gc
gc.collect()
initial = gc.mem_alloc()
for i in range(256):
    bytearray(16384)
assert gc.mem_alloc() - initial < 2 * 1024 * 1024
""")

    def test_self_referencing_contexts(self):
        self.block("""
import gc, contextvars
slot = contextvars.ContextVar('slot')
closed = []
async def pending():
    slot.set((asyncio.current_task(), bytearray(128 * 1024)))
    try:
        await asyncio.Event().wait()
    finally:
        closed.append(True)
""")
        for i in range(24):
            self.block("""
slot.set((asyncio.current_task(), bytearray(128 * 1024)))
asyncio.create_task(pending())
await asyncio.sleep_ms(0)
gc.collect()
""")
            if i == 2:
                self.block("gc.collect(); baseline = gc.mem_alloc()")
        self.block("""
assert len(closed) == 24
gc.collect()
growth = gc.mem_alloc() - baseline
assert growth < 512 * 1024, growth
""")

    def test_detached_exception(self):
        self.block("""
import gc, weakref
seen = []
reported = asyncio.Event()
def handle(loop, context):
    seen.append(weakref.ref(context['future']))
    reported.set()
asyncio.get_event_loop().set_exception_handler(handle)
async def fail():
    raise ValueError(bytearray(512 * 1024))
asyncio.create_task(fail())
await reported.wait()
""")
        # Let the scheduler advance past the exception and its stack roots.
        for _ in range(3):
            self.block("await asyncio.sleep_ms(0); gc.collect()")
        self.block("assert len(seen) == 1 and seen[0]() is None")


if __name__ == "__main__":
    test_drain.exe = sys.argv.pop(1)
    unittest.main()
