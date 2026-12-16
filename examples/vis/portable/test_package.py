"""Exercise the staged package command, including fail-closed declaration checks."""
import json
from pathlib import Path
import subprocess
import sys

root = Path(sys.argv[1]).resolve()
example = Path(sys.argv[2]).resolve()
manifest = json.loads((root / "vis-runtime.json").read_text())
cmd = [arg.replace("${runtime_dir}", str(root)) for arg in manifest["commands"]["package"]]
cmd[0] = str(root / cmd[0])


def ask(op, **extra):
    data = {"implementation": "extension.py", **extra}
    return json.loads(subprocess.check_output([*cmd, op], input=json.dumps(data).encode(), timeout=10))


declaration = json.loads((example / "vis-extension.json").read_text())
assert not ask("inspect", declaration=declaration)["ok"]
declaration["implementations"] = {"micropython": "extension.py"}
assert ask("inspect", declaration=declaration) == {"ok": True, "problems": []}
assert ask("files") == {"ok": True, "paths": ["extension.py"]}
assert ask("prepare") == {"ok": True, "artifacts": [], "prepared": {}}
assert not ask("files", implementation="../extension.py")["ok"]
declaration["dependencies"] = ["native-wheel"]
assert not ask("inspect", declaration=declaration)["ok"]
print("package ok")
