# The data codec cannot restore shared mutable objects.
import sys

if sys.implementation.name == "micropython":
    try:
        import _vis_block
    except ImportError:
        print("SKIP")
        raise SystemExit
    base = __file__.replace("\\", "/").rsplit("/", 1)[0] + "/../../examples/vis"
    sys.path.insert(0, base + "/peer")
    sys.path.insert(1, base)
    from adapter import Peer, restore_state

    class Sink:
        def send_bulk(self, ident, data):
            self.data = data

    def capture(scope):
        sink = Sink()
        peer = Peer(sink)
        peer.limits = {}
        peer.scope = scope
        result = peer.capture(dict(id=1, sink=dict(max_bytes=4096)))
        for row in result["omissions"]:
            assert "shared" in row["reason"].lower()
        values, _ = restore_state(sink.data, {})
        return sorted(values), sorted(row["name"] for row in result["omissions"])

    a = b = [7]
    kept, omitted = capture(dict(a=a, b=b, other=[7]))
    assert len(omitted) == 1 and omitted[0] in ("a", "b"), omitted
    assert sorted(kept + omitted) == ["a", "b", "other"]
    d = {"key": 1}
    assert capture(dict(pair=[d, d], equal=[{}, {}])) == (["equal"], ["pair"])
    assert capture(dict(first=[d], second={"inner": d}))[1] in (["first"], ["second"])
    assert capture(dict(single=d)) == (["single"], [])

print("ok")
