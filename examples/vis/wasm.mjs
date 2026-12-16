// One trusted session per fresh VM. Run inside a disposable Worker: blocking
// bytecode cannot yield to a JS interrupt. Terminate that Worker on timeout.
// read(URL) returns Python source. send(frame) receives protocol v2 objects;
// sendBulk(id, text) receives UTF-8 data. Use JSON-safe numbers. Authorize
// invoke on the host. Call post(reply, optionalBulk) for each tool reply and
// acknowledge BOTH invoke_cancel and the original invoke on cancellation.
// Await post(request) before the next request, except interrupts and replies.
// On rejection retire the VM. This transport is not a gateway or a sandbox.
export async function openSession(mp, read, send, sendBulk) {
    await Promise.all(["session.py", "peer/adapter.py", "peer/declarations.py", "wasm.py"].map(async path => {
        mp.FS.writeFile(path.split("/").at(-1), await read(new URL(path, import.meta.url)));
    }));
    const host = {
        send(text) { send(JSON.parse(text)); },
        bulk(id, text) { sendBulk(id, text); },
    };
    mp.registerJsModule("vis_host", host);
    const peer = mp.pyimport("wasm");
    let busy = false, closed = false;
    // Bulk values are UTF-8 JSON or checkpoint lines, sent separately by ID.
    return async function post(frame, bulk = null) {
        if (closed) throw Error("Session closed");
        const text = JSON.stringify(frame);
        if (busy) {
            if (frame.op && frame.op !== "interrupt") throw Error("Session busy");
            peer.enqueue(text, bulk);
            return;
        }
        busy = true;
        try {
            host.frame = text;
            host.bulkText = bulk;
            // Compile synchronously inside the port's top-level await window.
            await mp.runPythonAsync('__import__("wasm").prepare()');
            await peer.dispatch();
            closed = frame.op === "shutdown";
        } catch (error) {
            closed = true;
            throw error;
        } finally {
            host.frame = host.bulkText = null;
            busy = false;
        }
    };
}

// Pass an absolute URL for micropython.mjs. Use post as above. If an interrupt
// cannot finish the targeted eval in time, reject outstanding posts with
// stateLost=true. Discard old tool replies and cancel host calls. Restart by
// opening a NEW session, sending hello/configure and optionally restoring a
// checkpoint. No replay: a terminated block may already have had side effects.
export async function openWorkerSession(runtime, send, sendBulk, graceMs = 250) {
    const node = typeof process === "object" && process.versions?.node;
    const WorkerClass = node ? (await import("node:worker_threads")).Worker : Worker;
    const worker = new WorkerClass(new URL("./wasm_worker.mjs", import.meta.url), { type: "module" });
    const pending = new Map();
    let seq = 0, closed = false, active, timer;

    function close(message = "Session closed") {
        if (closed) return;
        closed = true;
        clearTimeout(timer);
        worker.terminate();
        const error = Object.assign(Error(message), { stateLost: true });
        for (const request of pending.values()) request.reject(error);
        pending.clear();
    }
    function receive({ seq, frame, id, text, error }) {
        if (closed) return;
        try {
            if (error) return close(error);
            if (frame) return send(frame);
            if (text !== undefined) return sendBulk(id, text);
            const request = pending.get(seq);
            pending.delete(seq);
            if (active === request) {
                active = undefined;
                clearTimeout(timer);
                timer = undefined;
            }
            request.resolve();
            if (request.op === "shutdown") close();
        } catch (error) {
            close(String(error));
        }
    }
    if (node) {
        worker.on("message", receive);
        worker.on("error", error => close(error.message));
        worker.on("exit", code => close(`Worker exited: ${code}`));
    } else {
        worker.onmessage = event => receive(event.data);
        worker.onerror = event => close(event.message);
        worker.onmessageerror = () => close("Worker message failed");
    }
    function dispatch(message) {
        return new Promise((resolve, reject) => {
            if (closed) throw Error("Session closed");
            const { id, op, eval: target } = message.frame ?? {};
            if (active && op && op !== "interrupt") throw Error("Session busy");
            const request = { id, op, resolve, reject };
            pending.set(++seq, request);
            if (op === "eval") active = request;
            // Enqueueing the interrupt is not proof the eval has stopped.
            if (op === "interrupt" && active && active.id === target && !timer) {
                timer = setTimeout(() => close("Interrupt timed out; session state lost"), graceMs);
            }
            try {
                worker.postMessage({ seq, ...message });
            } catch (error) {
                close(String(error));
            }
        });
    }
    await dispatch({ runtime: String(runtime) });
    return { post: (frame, bulk) => dispatch({ frame, bulk }), close };
}
