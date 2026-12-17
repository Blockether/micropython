"""Run with the native Vis interpreter and a 32 MiB heap."""

import asyncio
import gc
import sys

sys.path.append(sys.path[0] + "/..")
from adapter import Peer, restore_state
import declarations


async def test_lifetime():
    peer = Peer(None)
    source = "def kept(x): return x + 1"
    await peer.execute(source)
    await peer.execute("alias = kept; del kept")
    gc.collect()
    assert not list(declarations.capture(peer.scope, {}, peer.tracked))
    await peer.execute("kept = alias; del alias")
    assert dict(declarations.capture(peer.scope, {}, peer.tracked)) == {"kept": source}

    # The helper and a large, unrelated literal share a compiled block.
    for i in range(36):
        name = "helper" + str(i)
        await peer.execute(
            "payload = '" + "x" * 32768 + str(i) + "'\ndef " + name + "(): return 1"
        )
        assert name in peer.tracked
        await peer.execute("del payload, " + name)
        gc.collect()
        if i == 3:
            baseline = gc.mem_alloc()
    growth = gc.mem_alloc() - baseline
    assert growth < 256 * 1024, growth
    assert dict(declarations.capture(peer.scope, {}, peer.tracked)) == {"kept": source}

    scope = {}
    values, tracked = restore_state(
        b'{"definitions":[["kept","def kept(x): return x + 1"]]}\n', scope
    )
    scope.update(values)
    gc.collect()
    assert dict(declarations.capture(scope, {}, tracked)) == {"kept": source}
    del values
    scope["kept"] = None
    gc.collect()
    assert not list(declarations.capture(scope, {}, tracked))


asyncio.run(test_lifetime())
