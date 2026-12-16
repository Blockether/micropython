"""Build the Windows x64 session package using native MinGW and MSYS2 make."""

import json
from pathlib import Path
import shutil
import subprocess
import sys


def build(target, output):
    if sys.platform != "win32" or target != "windows-x64":
        raise SystemExit("Expected a Windows x64 host and target")
    root = Path(__file__).resolve().parent
    bash = Path("C:/msys64/usr/bin/bash.exe")
    subprocess.run([bash, "--noprofile", "--norc", "-ec", """
        export PATH="/mingw64/bin:/usr/bin:$PATH"
        git submodule update --init --checkout -- lib/micropython-lib
        make -C mpy-cross -j2 PYTHON=python
        make -C ports/windows -j2 PYTHON=python VARIANT=vis
    """], cwd=root, check=True)
    files = root / "examples/vis"
    descriptor = json.loads((files / "vis-runtime.json").read_text(encoding="utf-8"))
    descriptor["commands"]["session"][0] = "micropython.exe"
    boot = descriptor["sandbox"]["boot_read"]
    boot[boot.index("micropython")] = "micropython.exe"
    output.mkdir()
    shutil.copyfile(root / "ports/windows/build-vis/micropython.exe", output / "micropython.exe")
    for path in ("session.py", "peer/adapter.py", "peer/main.py"):
        shutil.copyfile(files / path, output / Path(path).name)
    (output / "vis-runtime.json").write_text(json.dumps(descriptor, indent=2), encoding="utf-8")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
