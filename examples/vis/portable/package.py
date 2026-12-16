"""Validate the portable extension contract without importing guest code."""
import json
import os
import sys
from adapter import Fault, check_declaration


def check_modules(path, depth=0):
    if depth > 16:
        raise Fault("unsupported", "Use at most 16 nested packages.")
    initialized = False
    for item in os.ilistdir(path):
        filename, mode = item[:2]
        if mode == 0x4000 and filename.isidentifier():
            check_modules(path + "/" + filename, depth + 1)
        elif mode == 0x8000 and filename.endswith(".py") and filename[:-3].isidentifier():
            if filename == "__init__.py":
                initialized = True
        else:
            raise Fault("unsupported", "Use only Python modules and packages under src.")
    if depth and not initialized:
        raise Fault("unsupported", "Include __init__.py in each package.")


def source_files(root, loose=False):
    # Accept only this small, dependency-free TOML subset. Never evaluate TOML as Python.
    if not isinstance(root, str) or not root.startswith("/"):
        raise Fault("invalid-entry", "Expected an absolute package directory.")
    files = {item[0]: item[1] for item in os.ilistdir(root)}
    if loose and "vis-extension.json" in files:
        raise Fault("unsupported", "Bind a package through its manifest.")
    if any(item in files for item in ("requirements.lock", "wheelhouse", "wheel-index",
                                      "requirements.txt")):
        raise Fault("unsupported", "This worker cannot install dependencies.")
    if "pyproject.toml" not in files:
        return []
    if files["pyproject.toml"] != 0x8000 or files.get("src") != 0x4000:
        raise Fault("unsupported", "Use a regular project file and src directory.")
    with open(root + "/pyproject.toml", "rb") as file:
        data = file.read(4097)
    if len(data) > 4096 or data.decode().replace("\r\n", "\n").strip() != (
        '[tool.vis]\nsource_paths = ["src"]'
    ):
        raise Fault("unsupported", "Only a dependency-free tool.vis src directory is supported.")
    check_modules(root + "/src")
    return ["pyproject.toml", "src"]


def package(op, request):
    if request.get("implementation") != "extension.py":
        raise Fault("unsupported", "Expected extension.py")
    key = "snapshot" if op == "prepare" else "root"
    extra = source_files(request[key]) if key in request else []
    if op == "inspect":
        declaration = request["declaration"]
        check_declaration(declaration)
        if declaration["implementations"].get("micropython") != "extension.py":
            raise Fault("unsupported", "Declare a portable implementation explicitly.")
        return {"problems": []}
    if op == "files":
        return {"paths": ["extension.py"] + extra}
    if op == "prepare":
        return {"artifacts": [], "prepared": {}}
    raise Fault("unsupported", "Unknown package operation")


def main():
    try:
        result = package(sys.argv[1], json.loads(sys.stdin.read(1 << 20)))
        result["ok"] = True
    except Fault as error:
        result = {"ok": False, "error": {"code": error.args[0], "message": error.args[1]}}
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        result = {"ok": False, "error": {"code": "invalid", "message": "Invalid package request"}}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
