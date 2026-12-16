// Install in a fresh VM. The caller supplies adapter files and one trusted entry.
export function install(mp, read, source) {
    mp.FS.mkdir("blockether");
    for (const path of ["adapter.py", "blockether/__init__.py", "blockether/vis.py"]) {
        mp.FS.writeFile(path, read(path));
    }
    mp.globals.set("source", source);
    mp.runPython("from adapter import Worker\nworker = Worker(source)");
    return async line => {
        mp.globals.set("line", line);
        await mp.runPythonAsync("reply = await worker.reply(line)");
        return mp.globals.get("reply");
    };
}
