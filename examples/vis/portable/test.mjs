import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const [engine, directory] = process.argv.slice(2);
const here = fileURLToPath(new URL(".", import.meta.url));
const declaration = JSON.parse(readFileSync(join(directory, "vis-extension.json")));
const source = readFileSync(join(directory, declaration.implementations.python), "utf8");
const hello = { op: "hello", protocol_version: 1, role: "extension" };
const bind = { op: "bind", implementation: "extension.py", declaration };
const call = { op: "call", call: "a", kind: "tool", target: "greet", arguments: { name: "Ada" } };
const frames = [
    call, hello, hello, { ...bind, implementation: "other.py" }, bind, bind, call,
    { ...call, arguments: {} },
    { ...call, arguments: { name: 7 } },
    { ...call, arguments: { name: "Ada", extra: true } },
    { ...call, target: "__import__" },
    { ...call, kind: "callback" },
    { ...call, arguments: { name: "Łukasz 👋" } },
    { op: "stop" },
].map((frame, id) => JSON.stringify({ id: id + 1, ...frame }));

let replies;
if (engine.endsWith(".mjs")) {
    const { loadMicroPython } = await import(pathToFileURL(engine));
    const { install } = await import("./web.mjs");
    const read = path => readFileSync(join(here, path), "utf8");
    const request = install(await loadMicroPython(), read, source);
    replies = [];
    for (const frame of frames) replies.push(JSON.parse(await request(frame)));
} else {
    const run = spawnSync(engine, [join(here, "native.py"), join(directory, "extension.py")], {
        input: frames.join("\n") + "\n", encoding: "utf8",
    });
    if (run.error) throw run.error;
    assert.equal(run.status, 0, run.stderr + run.stdout);
    replies = run.stdout.trim().split("\n").map(line => JSON.parse(line));
}
assert.deepEqual(replies.map(r => r.id), frames.map((_, i) => i + 1));
assert.deepEqual(replies.map(r => r.error?.code ?? r.value), [
    "unsupported", { protocol_version: 1, capabilities: [] }, "protocol-mismatch",
    "invalid-entry", { bound: ["greet"] }, "unsupported", "Hello, Ada!",
    "extension-error", "extension-error", "extension-error", "unknown-target", "unknown-target",
    "Hello, Łukasz 👋!", null,
]);
console.log("Greeter dispatch ok:", engine);
