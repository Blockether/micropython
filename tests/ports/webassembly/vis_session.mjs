// requires: vis-profile
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { openSession } from "../../../examples/vis/wasm.mjs";

const { loadMicroPython } = await import(pathToFileURL(process.argv[2]));
const deadline = setTimeout(() => {
    throw Error("session timed out");
}, 5000);
let state;
const frames = [];
const read = (url) => readFile(url, "utf8");
let post = await openSession(
    await loadMicroPython(),
    read,
    (frame) => {
        frames.push(frame);
        if (frame.event === "output" && frame.text === "ready\n") {
            setTimeout(
                () =>
                    post({ id: 13, op: "interrupt", eval: 12, reason: "user" }),
                10,
            );
        }
        if (frame.op === "invoke") {
            assert.equal(frame.tool, "demo.echo");
            if (frame.args.value === "hold") {
                setTimeout(
                    () =>
                        post({
                            id: 5,
                            op: "interrupt",
                            eval: 4,
                            reason: "user",
                        }),
                    10,
                );
            } else {
                post({ id: frame.id, value: frame.args.value });
            }
        } else if (frame.op === "invoke_cancel") {
            assert.equal(frame.call, 2);
            post({ id: frame.id, value: "accepted" });
            post({
                id: frame.call,
                error: { code: "cancelled", message: "stopped" },
            });
        }
    },
    (id, text) => {
        state = text;
    },
);
async function ask(id, op, fields = {}) {
    await post({ id, op, ...fields });
    const reply = frames.at(-1);
    assert.equal(reply.id, id);
    assert.equal(reply.error, undefined);
    return reply.value;
}
async function block(id, text, status = "ok") {
    const result = await ask(id, "eval", { revision: 1, source: { text } });
    assert.equal(result.status, status, JSON.stringify(result));
    assert.equal(result.reusable, true);
    return frames
        .filter((f) => f.eval === id && f.event === "output")
        .map((f) => f.text)
        .join("");
}
const hello = await ask(1, "hello", {
    role: "session",
    protocol_version: 2,
    limits: {},
    features: [],
});
assert.equal(hello.protocol_version, 2);
assert.equal(hello.role, "session");
await ask(2, "configure", {
    revision: 1,
    context: { n: 41 },
    tools: [
        {
            id: "demo.echo",
            path: ["echo"],
            params: [{ name: "value", kind: "positional_or_keyword" }],
        },
    ],
});
await block(3, "saved = await echo(ctx['n'])");
await block(
    4,
    "try:\n await echo('hold')\nfinally:\n saved += 1",
    "interrupted",
);
assert(frames.some((f) => f.id === 5 && f.value === "accepted"));
assert(frames.some((f) => f.op === "invoke_cancel"));
assert.equal(await block(6, "print(saved)"), "42\n");
await block(7, "if", "error");
assert.equal(await ask(8, "interrupt", { eval: 4 }), "already_done");
assert.deepEqual(await ask(9, "capture", { sink: { max_bytes: 4096 } }), {
    omissions: [],
});
assert.equal(state, '["saved",42]\n');
await block(
    10,
    `
finished = False
async def child():
    global finished
    try:
        await asyncio.sleep(10)
    finally:
        finished = True
asyncio.create_task(child())
await asyncio.sleep_ms(5)
`,
);
assert.equal(await block(11, "print(finished)"), "True\n");
await block(12, "print('ready')\nawait asyncio.sleep(10)", "interrupted");
assert(frames.some((f) => f.id === 13 && f.value === "accepted"));
assert.equal(
    await block(14, "print(await gather(echo(1), echo(2)))"),
    "[1, 2]\n",
);
await ask(15, "shutdown");
post = await openSession(await loadMicroPython(), read, (frame) =>
    frames.push(frame),
);
await ask(1, "hello", {
    role: "session",
    protocol_version: 2,
    limits: {},
    features: [],
});
await ask(2, "configure", { revision: 1, context: {}, tools: [] });
const source = {
    bytes: Buffer.byteLength(state),
    sha256: createHash("sha256").update(state).digest("hex"),
};
await post({ id: 3, op: "restore", codec: hello.codec, source }, state);
assert.deepEqual(frames.at(-1), { id: 3, value: {} });
assert.equal(await block(4, "print(saved)"), "42\n");
await ask(5, "shutdown");
clearTimeout(deadline);
console.log("Vis session and cancellation ok");
