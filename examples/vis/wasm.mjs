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

// Opt in by supplying fresh hello/configure frames (handled privately). Await
// post(eval) for the checkpoint acknowledgement, not just the eval reply. Save
// session.checkpoint on the host; pass it here on explicit restart. Only use
// trusted snapshots: the seal checks corruption, not provenance. Check omissions
// and eval ID: a failed capture leaves the previous snapshot, and a killed block
// loses its changes. Never replay calls or forward replies from an old worker.
export async function openCheckpointedWorker(runtime, send, sendBulk, {
    hello, configure, checkpoint, graceMs,
}) {
    if (hello.op !== "hello" || configure.op !== "configure") throw Error("Expected hello/configure");
    let control, evaluating;
    const worker = await openWorkerSession(runtime, frame => {
        if (control && frame.id === control.id && !frame.op) {
            control.reply = frame;
            return;
        }
        if (evaluating && frame.id === evaluating.id && frame.value?.status) {
            evaluating.reusable = frame.value.reusable;
        }
        send(frame);
    }, (id, text) => {
        if (control && id === control.id) control.text = text;
        else sendBulk(id, text);
    }, graceMs);

    async function internal(frame, bulk) {
        control = { id: frame.id };
        try {
            await worker.post(frame, bulk);
            if (control.reply.error) throw Error(control.reply.error.message);
            return { ...control.reply.value, text: control.text };
        } finally {
            control = undefined;
        }
    }

    let codec, sink;
    try {
        const welcome = await internal(hello);
        codec = welcome.codec;
        sink = { max_bytes: welcome.limits.state_bytes ?? 1 << 20 };
        await internal(configure);
        if (checkpoint) {
            const { codec, source, text } = checkpoint;
            await internal({ id: 0, op: "restore", codec, source }, text);
        }
    } catch (error) {
        worker.close();
        throw error;
    }

    async function post(frame, bulk) {
        if (evaluating && frame.op && frame.op !== "interrupt") throw Error("Session busy");
        if (frame.op !== "eval") return worker.post(frame, bulk);
        evaluating = { id: frame.id };
        try {
            await worker.post(frame, bulk);
            if (evaluating.reusable === undefined) return; // Rejected before evaluation.
            if (!evaluating.reusable) return { checkpointError: Error("Session not reusable") };
            try {
                const { text, omissions } = await internal({ id: 0, op: "capture", sink });
                const bytes = new TextEncoder().encode(text);
                const hash = await crypto.subtle.digest("SHA-256", bytes);
                const sha256 = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
                const source = { bytes: bytes.length, sha256 };
                checkpoint = { eval: evaluating.id, codec, source, text, omissions };
                return { checkpoint };
            } catch (checkpointError) {
                if (checkpointError.stateLost) throw checkpointError;
                return { checkpointError };
            }
        } finally {
            evaluating = undefined;
        }
    }
    return { post, close: worker.close, get checkpoint() { return checkpoint; } };
}
