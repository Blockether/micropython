// Run with node test_environ.mjs ./build-vis-pyscript/micropython.mjs
import assert from "node:assert/strict";
const { loadMicroPython } = await import(process.argv[2]);

process.env.VIS_HOST_ONLY = "host";
const env = { VIS_KEY: "café", EMPTY: "" };
const first = await loadMicroPython({ env });
env.VIS_KEY = "changed";
first.runPython(`
import os, gc
assert os.getenv("VIS_HOST_ONLY") is None
assert os.environ.copy() == {"VIS_KEY": "café", "EMPTY": ""}
assert os.getenv("EMPTY", "fallback") == ""
os.putenv("VIS_KEY", "from-python")
gc.collect()
assert os.environ["VIS_KEY"] == "from-python"
os.environ["VIS_HOST_ONLY"] = "guest"
assert os.getenv("VIS_HOST_ONLY") == "guest"
snapshot = os.environ.copy()
os.unsetenv("VIS_KEY")
os.unsetenv("VIS_KEY")
assert snapshot["VIS_KEY"] == "from-python"
assert os.getenv("VIS_KEY", 42) == 42
del os.environ["EMPTY"]
assert os.environ.copy() == {"VIS_HOST_ONLY": "guest"}
for key, value, exc in [("", "x", ValueError), ("a=b", "x", ValueError),
                        ("a", "x\\0y", ValueError), ("a", 1, TypeError)]:
    try:
        os.putenv(key, value)
    except exc:
        continue
    raise AssertionError(key)
`);
assert.equal(process.env.VIS_HOST_ONLY, "host");
assert.equal(env.VIS_KEY, "changed");
const snapshot = first.globals.get("snapshot");
const second = await loadMicroPython();
second.runPython(`
import os
assert os.environ.copy() == {}
assert os.getenv("VIS_HOST_ONLY") is None
os.putenv("VIS_HOST_ONLY", "second")
`);
// A second load must not retarget conversions or frees on the first heap.
first.runPython('assert os.getenv("VIS_HOST_ONLY") == "guest"');
assert.equal(snapshot.VIS_KEY, "from-python");
assert.deepEqual(Object.keys(snapshot), ["VIS_KEY", "EMPTY", "VIS_HOST_ONLY"]);
assert.deepEqual(
    Object.keys(first.PyProxy.toJs(snapshot)),
    Object.keys(snapshot),
);
assert.equal(process.env.VIS_HOST_ONLY, "host");
