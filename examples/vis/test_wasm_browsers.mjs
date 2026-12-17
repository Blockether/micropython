// SPDX-License-Identifier: MIT
// From Vis: NODE_PATH=apps/vis-companion/node_modules node target/vis-micropython/examples/vis/test_wasm_browsers.mjs 100
// Requires Playwright browsers and ports/webassembly/build-vis-pyscript.
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { once } from "node:events";

const playwright = createRequire(import.meta.url)("playwright");
const count = Number(process.argv[2] ?? 100);
if (!Number.isSafeInteger(count) || count < 1) throw Error("Expected a positive restart count");

// A loopback origin allows module workers and Web Crypto without a TLS setup.
const files = new Map([["/", ["text/html", "<!doctype html>"]]]);
for (const name of ["wasm.mjs", "wasm_worker.mjs", "session.py", "peer/adapter.py",
    "peer/declarations.py", "wasm.py", "micropython.mjs", "micropython.wasm"]) {
    const path = name.startsWith("micropython.") ? `../../ports/webassembly/build-vis-pyscript/${name}` : name;
    const type = name.endsWith(".wasm") ? "application/wasm" : name.endsWith(".mjs") ? "text/javascript" : "text/plain";
    files.set(`/${name}`, [type, await readFile(new URL(path, import.meta.url))]);
}
const server = createServer((request, response) => {
    const file = files.get(request.url);
    if (!file) return response.writeHead(404).end();
    response.writeHead(200, { "Content-Type": file[0] }).end(file[1]);
});

async function exercise(count) {
    const { openCheckpointedWorker } = await import("/wasm.mjs");
    const runtime = new URL("/micropython.mjs", location.href);
    let session, interrupt, checkpoint;
    const output = [];
    function send(frame) {
        if (frame.text === undefined) return;
        output.push(frame.text);
        if (frame.text === "ready\n") {
            interrupt = session.post({ id: frame.eval + 1, op: "interrupt", eval: frame.eval, reason: "user" }).catch(e => e);
        }
    }
    function block(id, text) {
        return session.post({ id, op: "eval", revision: 1, source: { text } });
    }
    for (let i = 0; i <= count; i++) {
        console.debug(`Restart ${i}: open`);
        session = await openCheckpointedWorker(runtime, send, () => { throw Error("Unexpected bulk"); }, {
            hello: { id: 1, op: "hello", role: "session", protocol_version: 2, limits: {}, features: [] },
            configure: { id: 2, op: "configure", revision: 1, context: {}, tools: [] },
            checkpoint, graceMs: 30,
        });
        try {
            console.debug(`Restart ${i}: eval`);
            const id = 3 + i * 3;
            // A replay would emit another ready marker or overwrite the counter.
            const result = await block(id, i ? "print(saved)\nsaved[0] += 1" : "saved = [1, '🍐']");
            if (result?.checkpointError) throw result.checkpointError;
            if (result?.checkpoint?.eval !== id || output.join("") !== (i ? `[${i}, '🍐']\n` : "")) {
                throw Error(`Restart ${i}: unexpected checkpoint or output ${JSON.stringify(output)}`);
            }
            if (i === count) break;
            output.length = 0;
            interrupt = null;
            console.debug(`Restart ${i}: interrupt`);
            // Bound CPU time: WebKit can leave tight WASM loops running after
            // terminate(). Test host recovery, not physical thread teardown.
            const failure = await block(id + 1, `import time
saved[0] = -1
print('ready')
start = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), start) < 500: pass`).catch(e => e);
            const stopped = await interrupt;
            if (!failure?.stateLost || !stopped?.stateLost || !stopped.message.includes("Interrupt timed out") ||
                output.join("") !== "ready\n" || session.checkpoint !== result.checkpoint) {
                throw Error(`Restart ${i}: expected forced termination with last committed state`);
            }
            checkpoint = structuredClone(session.checkpoint);
            output.length = 0;
        } finally {
            session.close();
        }
    }
}

async function run(name) {
    const browser = await playwright[name].launch();
    let timer;
    try {
        const page = await browser.newPage();
        let stage = "starting";
        page.on("console", msg => { if (msg.type() === "debug") stage = msg.text(); });
        page.on("pageerror", console.error);
        await page.goto(`http://127.0.0.1:${server.address().port}/`);
        await Promise.race([page.evaluate(exercise, count), new Promise((_, reject) => {
            timer = setTimeout(() => reject(Error(`Worker timed out: ${stage}`)), 15000 + count * 2000);
        })]);
        console.log(`${name} ${browser.version()}: ${count} forced restarts ok`);
    } finally {
        clearTimeout(timer);
        await browser.close();
    }
}

server.listen(0, "127.0.0.1");
await once(server, "listening");
try {
    await Promise.all(["chromium", "firefox", "webkit"].map(name => run(name).catch(error => {
        console.error(name, error);
        process.exitCode = 1;
    })));
} finally {
    server.close();
}
