// Run from the fork root: node tools/vis-check.mjs <native executable> <micropython.mjs>
import { strict as assert } from "node:assert";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [, , native, wasm] = process.argv;
const { loadMicroPython } = await import(pathToFileURL(resolve(wasm)));
const mp = await loadMicroPython({ heapsize: 8 * 1024 * 1024 });
mp.registerJsModule("host", { echo: async (value) => value });
await mp.runPythonAsync("import host\nanswer = await host.echo(42)");
await mp.runPythonAsync("assert answer == 42");
const nativeRun = (code) => execFileSync(native, ["-c", code], { timeout: 10000, encoding: "utf8" });
assert.equal(nativeRun("import asyncio\nawait asyncio.sleep(0)\nprint(42)"), "42\n");
assert.equal(nativeRun(`import asyncio, _thread
main = _thread.get_ident()
worker = await asyncio.to_thread(_thread.get_ident)
print(main != worker)`), "True\n");

const probes = {
    json: `import json
payload = {"key": ["żółć 😀", None, True]}
for ascii_only in (False, True):
    text = json.dumps(payload, ensure_ascii=ascii_only)
    assert ("ż" in text) == (not ascii_only)
    assert json.loads(text) == payload`,
    unpack: `a = {"n": 1}
b = {"n": 2}
assert {**a, "extra": 3, **b} == {"n": 2, "extra": 3}`,
    regex: `import re
m = re.match(r"(?P<key>[a-z]+)=(?P<value>[0-9]+)", "id=42")
assert m.group("key") == "id"
assert m.groupdict() == {"key": "id", "value": "42"}`,
    match: `result = None
match {"value": 42}:
    case {"value": number} if number > 0:
        result = number
    case _:
        result = 0
assert result == 42`,
};
for (const [name, code] of Object.entries(probes)) {
    nativeRun(code);
    await mp.runPythonAsync(code);
    console.log(`${name}: native + WASM`);
}
