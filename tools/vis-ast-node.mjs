#!/usr/bin/env node
// Run the vis-ast.py driver on the webassembly port, like the Unix CLI:
//   vis-ast-node.mjs [-X heapsize=32m] -c CODE < requests
// MICROPY_MICROPYTHON_MJS names the build, by default build-vis.
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const mjs = resolve(
    process.env.MICROPY_MICROPYTHON_MJS ||
        `${here}/../ports/webassembly/build-vis/micropython.mjs`,
);
let heapsize = 32 * 1024 * 1024;
// In words. The default 2k words is too few for ast.dump and ast.unparse of
// the deeper fixtures; Unix runs them on its C stack.
const pystack = parseInt(process.env.MICROPY_PYSTACK || "65536");
let code;
const args = process.argv.slice(2);
for (let i = 0; i < args.length; i++) {
    if (args[i] === "-X" && args[i + 1]?.startsWith("heapsize=")) {
        const value = args[++i].slice(9);
        const scale = { k: 1024, m: 1024 * 1024 }[value.slice(-1).toLowerCase()] || 1;
        heapsize = parseInt(value) * scale;
    } else if (args[i] === "-c") {
        code = args[++i];
    }
}
if (code === undefined) {
    process.stderr.write("usage: vis-ast-node.mjs [-X heapsize=N] -c CODE\n");
    process.exit(2);
}
const { loadMicroPython } = await import(pathToFileURL(mjs));
const mp = await loadMicroPython({
    pystack,
    heapsize,
    stdout: (data) => process.stdout.write(data),
    linebuffer: false,
});
// The port has no stdin stream: give the code its lines as sys.stdin.
mp.globals.set("_vis_stdin", readFileSync(0, "utf8"));
// The port's sys has no stdin and is read-only, so imports of sys get a
// stand-in that adds stdin and passes the rest on.
mp.runPython(`
import io, sys
class _Sys:
    stdin = io.StringIO(_vis_stdin)
    real = sys
    def __getattr__(self, name):
        return getattr(self.real, name)
sys.modules["sys"] = _Sys()
del _vis_stdin, _Sys, io, sys
`);
try {
    mp.runPython(code);
} catch (error) {
    process.stderr.write(`${error}\n`);
    process.exit(1);
}
