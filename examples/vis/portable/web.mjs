// Install in a fresh VM. The caller supplies adapter files and one trusted entry.
export function install(mp, read, source, declaration, packageDir) {
    if (typeof packageDir !== "string" || !packageDir.trim() || packageDir.length > 4096) {
        throw new TypeError("Supply the trusted package directory.");
    }
    mp.FS.mkdir("blockether");
    for (const path of ["adapter.py", "blockether/__init__.py", "blockether/vis.py"]) {
        mp.FS.writeFile(path, read(path));
    }
    mp.globals.set("source", source);
    mp.globals.set("manifest", JSON.stringify(declaration));
    mp.globals.set("package_dir", packageDir);
    mp.runPython(`
import json
from adapter import Worker, Fault
trusted = json.loads(manifest)
def load(path):
    if path != package_dir:
        raise Fault("invalid-entry", "Package directory mismatch.")
    return source, trusted, None
worker = Worker(load)
`);
    let busy = false;
    return async line => {
        if (busy) throw new Error("Await the previous worker reply first.");
        busy = true;
        try {
            mp.globals.set("line", line);
            await mp.runPythonAsync("reply = await worker.reply(line)");
            return mp.globals.get("reply");
        } finally {
            busy = false;
        }
    };
}
