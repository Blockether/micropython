# requires: vis-profile

from importlib import metadata

assert metadata.version("vis-probe") == "1.2.3"
assert metadata.distribution("VIS_probe").read_text("missing") is None
(entry,) = metadata.entry_points(group="vis.extensions", name="sample")
assert entry.load()() == 42
assert not metadata.entry_points(group="vis.extensions", name="absent")
print("ok")
