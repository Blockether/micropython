// SPDX-License-Identifier: MIT
// node examples/vis/test_wasm_worker.mjs ports/webassembly/build-vis-pyscript/micropython.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { openWorkerSession, openCheckpointedWorker } from "./wasm.mjs";

const runtime = pathToFileURL(process.argv[2]);
const deadline = setTimeout(() => { throw Error("worker timed out"); }, 10000);
const frames = [];
let interrupt, checkpoint;
function send(frame) {
    frames.push(frame);
    if (frame.text === "ready\n" || frame.text === "stale\n") {
        const target = frame.text === "stale\n" ? 3 : frame.eval;
        interrupt = session.post({ id: frame.eval + 10, op: "interrupt", eval: target, reason: "user" });
    }
}
async function start() {
    const worker = await openWorkerSession(runtime, send, (id, text) => { checkpoint = text; });
    await worker.post({ id: 1, op: "hello", role: "session", protocol_version: 2, limits: {}, features: [] });
    await worker.post({ id: 2, op: "configure", revision: 1, context: {}, tools: [] });
    return worker;
}
function block(id, text) {
    return session.post({ id, op: "eval", revision: 1, source: { text } });
}
function recover(checkpoint) {
    return openCheckpointedWorker(runtime, send, () => assert.fail("private bulk"), {
        hello: { id: 1, op: "hello", role: "session", protocol_version: 2, limits: { state_bytes: 64, metadata_bytes: 128 }, features: [] },
        configure: { id: 2, op: "configure", revision: 1, context: {}, tools: [] },
        checkpoint,
    });
}
let session = await start();
try {
    await block(3, "saved = 42\nprint('ready')\nawait asyncio.sleep(10)");
    await interrupt;
    assert(frames.some(f => f.id === 3 && f.value.status === "interrupted"));
    // Neither a stale interrupt nor the first timer may kill the next block.
    await block(4, "print('stale')\nawait asyncio.sleep_ms(350)\nprint(saved)");
    await interrupt;
    assert(frames.some(f => f.id === 14 && f.value === "already_done"));
    assert(frames.some(f => f.text === "42\n"));
    await session.post({ id: 7, op: "capture", sink: { max_bytes: 4096 } });
    assert.equal(checkpoint, '["saved",42]\n');
    interrupt = null;
    await assert.rejects(block(5, "print('ready')\nwhile True: pass"), { stateLost: true });
    await assert.rejects(interrupt, { stateLost: true, message: /Interrupt timed out/ });
    assert(!frames.some(f => f.id === 5));
    await assert.rejects(block(6, "pass"), /closed/);
    session = await start();
    await block(3, "print('saved' in globals())");
    assert(frames.some(f => f.text === "False\n"));
    await session.post({ id: 4, op: "shutdown" });

    frames.length = 0;
    session = await recover();
    await block(3, "saved = 1");
    await block(4, "saved = '🍐'\nlarge = 'x' * 100");
    assert.deepEqual(frames.map(f => f.id), [3, 4]);
    assert.equal(session.checkpoint.eval, 4);
    assert.deepEqual(session.checkpoint.omissions.map(o => o.name), ["large"]);
    // A failed capture must report the gap, not overwrite the last good state.
    const gap = await block(5, "too_big = large");
    assert.match(gap.checkpointError.message, /metadata limit/);
    interrupt = null;
    await assert.rejects(block(6, "saved = 'lost'\nprint('ready')\nwhile True: pass"), { stateLost: true });
    await assert.rejects(interrupt, { stateLost: true });
    const saved = JSON.parse(JSON.stringify(session.checkpoint));
    assert.equal(saved.eval, 4);
    await assert.rejects(recover({ ...saved, text: saved.text.replace("saved", "other") }), /blob/i);
    session = await recover(saved);
    assert.deepEqual(session.checkpoint.omissions, saved.omissions);
    await block(7, "print(saved, 'large' in globals(), 'too_big' in globals())");
    assert(frames.some(f => f.text === "🍐 False False\n"));
    assert.deepEqual(session.checkpoint.omissions, []);
    await session.post({ id: 8, op: "eval", revision: 99, source: { text: "pass" } });
    assert.equal(frames.at(-1).error.code, "revision");
    assert.equal(session.checkpoint.eval, 7);
    await block(9, "del saved");
    assert.equal(session.checkpoint.text, "");
    session.close();
    session = await recover(session.checkpoint);
    await block(10, "print('saved' in globals())");
    assert(frames.some(f => f.text === "False\n"));
} finally {
    session.close();
    clearTimeout(deadline);
}
console.log("Worker interrupt, forced termination, fresh session and checkpoint recovery ok");
