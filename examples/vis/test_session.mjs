import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const { loadMicroPython } = await import(pathToFileURL(process.argv[2]));
const mp = await loadMicroPython();
const source = name => readFileSync(new URL(name, import.meta.url), "utf8");
mp.FS.writeFile("session.py", source("session.py"));
mp.runPython(source("test_session.py"));
await mp.runPythonAsync("await check()");
mp.registerJsModule("host", {
    async invoke(revision, id, payload) {
        return `${revision}:${id}:${payload.value}`;
    },
});
await mp.runPythonAsync(`
import host
from session import bind as install
other = {}
install(other, {}, {"send": ("example.send", ("value",))}, 8, host.invoke)
saved_reply = await other["send"]("hello")
`);
mp.runPython('assert saved_reply == "8:example.send:hello"');
console.log("Promise and persistent globals ok");
