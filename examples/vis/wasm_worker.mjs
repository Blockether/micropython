// SPDX-License-Identifier: MIT
import { openSession } from "./wasm.mjs";

const node = typeof process === "object" && process.versions?.node;
const port = node ? (await import("node:worker_threads")).parentPort : self;
const send = message => port.postMessage(message);
const read = node
    ? url => import("node:fs/promises").then(fs => fs.readFile(url, "utf8"))
    : async url => {
        const response = await fetch(url);
        if (!response.ok) throw Error(`Cannot load ${url}: ${response.status}`);
        return response.text();
    };
let post;
async function receive({ seq, runtime, frame, bulk }) {
    try {
        if (runtime) {
            const { loadMicroPython } = await import(runtime);
            post = await openSession(await loadMicroPython(), read,
                frame => send({ frame }), (id, text) => send({ id, text }));
        } else {
            await post(frame, bulk);
        }
        send({ seq });
    } catch (error) {
        send({ error: String(error) });
    }
}
if (node) port.on("message", receive);
else port.onmessage = event => receive(event.data);
