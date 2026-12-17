# requires: vis-profile
# Check identity across and within checkpoint rows.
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
        assert not result["omissions"]
        return restore_state(sink.data, {})[0]

    s = {1, 2}
    sets = capture(dict(a=s, b=s, nested=(s, [s])))
    assert sets["a"] is sets["b"] is sets["nested"][0] is sets["nested"][1][0]
    a = [7]
    d = {"list": a}
    a.append(d)
    restored = capture(dict(a=a, b=a, c=[d, d], equal=[{}, {}]))
    assert restored["a"] is restored["b"]
    assert restored["a"][1] is restored["c"][0] is restored["c"][1]
    assert restored["c"][0]["list"] is restored["a"]
    assert restored["equal"][0] is not restored["equal"][1]
    for index in (b"true", b"-1", b"0", b"1"):
        try:
            restore_state(b'["a",["ref",' + index + b']]\n', {})
        except ValueError:
            continue
        raise AssertionError(index)

print("ok")
