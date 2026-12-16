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
