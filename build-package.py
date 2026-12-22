"""Build the Windows session package using native MinGW and MSYS2 make."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def build(target, output):
    machines = {"windows-x64": 0x8664, "windows-arm64": 0xAA64}
    if sys.platform != "win32" or target not in machines:
        raise SystemExit("Expected Windows and a windows-x64 or windows-arm64 target")
    root = Path(__file__).resolve().parent
    bash = Path(os.environ.get("MSYS2_ROOT", "C:/msys64")) / "usr/bin/bash.exe"
    subprocess.run(
        [
            bash,
            "--noprofile",
            "--norc",
            "-ec",
            """
        export CFLAGS_EXTRA="-DMICROPY_VIS_PROFILE=1"
        flags=()
        if [[ $1 == windows-arm64 ]]; then
            export PATH="/clangarm64/bin:/usr/bin:$PATH"
            # Clang reports windows-gnu, but the makefiles look for mingw to
            # link fmode.c and append .exe. LLD does not support GNU --cref.
            flags=(CC=clang COMPILER_TARGET=aarch64-w64-mingw32 LDFLAGS_ARCH=-Wl,--gc-sections)
        else
            export PATH="/mingw64/bin:/usr/bin:$PATH"
        fi
        git submodule update --init --checkout -- lib/micropython-lib
        make -C mpy-cross -j2 PYTHON=python "${flags[@]}"
        make -C ports/windows -j2 PYTHON=python VARIANT=vis FROZEN_MANIFEST=../../examples/vis/manifest.py "${flags[@]}"
    """,
            "build-package",
            target,
        ],
        cwd=root,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    exe = root / "ports/windows/build-vis/micropython.exe"
    # Windows on ARM can run x64 binaries under emulation. Check the PE machine.
    with exe.open("rb") as stream:
        stream.seek(0x3C)
        stream.seek(int.from_bytes(stream.read(4), "little"))
        if stream.read(6) != b"PE\0\0" + machines[target].to_bytes(2, "little"):
            raise SystemExit(f"Expected a native {target} executable")
    files = root / "examples/vis"
    descriptor = json.loads((files / "vis-runtime.json").read_text(encoding="utf-8"))
    descriptor["commands"]["session"][0] = "micropython.exe"
    boot = descriptor["sandbox"]["boot_read"]
    # The extension worker uses Unix polling. Windows ships the session peer only.
    descriptor["roles"].remove("extension")
    del descriptor["commands"]["extension"], descriptor["commands"]["package"]
    del descriptor["protocols"]["extension"]
    descriptor["sandbox"]["network"] = {"session": "none"}
    boot.remove("portable")
    boot[boot.index("micropython")] = "micropython.exe"
    output.mkdir()
    shutil.copyfile(root / "LICENSE", output / "LICENSE")
    licenses = output / "licenses"
    licenses.mkdir()
    for name in ("common.txt", "windows.txt"):
        shutil.copyfile(files / "notices" / name, licenses / name)
    shutil.copyfile(root / "lib/micropython-lib/LICENSE", licenses / "micropython-lib.txt")
    shutil.copyfile(exe, output / "micropython.exe")
    shutil.copyfile(files / "peer/main.py", output / "main.py")
    shutil.copyfile(files / "vis-tests.json", output / "vis-tests.json")
    (output / "vis-runtime.json").write_text(json.dumps(descriptor, indent=2), encoding="utf-8")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
