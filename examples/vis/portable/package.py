"""Validate the portable extension contract without importing guest code."""

import json
import os
import sys
from adapter import Fault, check_declaration


def check_modules(path, names, depth=0):
    if depth > 16:
        raise Fault("unsupported", "Use at most 16 nested packages.")
    initialized = False
    for item in os.ilistdir(path):
        filename, mode = item[:2]
        if mode == 0x4000 and filename.isidentifier():
            name = filename
            check_modules(path + "/" + filename, set(), depth + 1)
        elif mode == 0x8000 and filename.endswith(".py") and filename[:-3].isidentifier():
            name = filename[:-3]
            if filename == "__init__.py":
                initialized = True
        else:
            raise Fault(
                "unsupported", "Use only Python modules and packages in source directories."
            )
        # Avoid platform-dependent package/module shadowing, including across source roots.
        if name.lower() in names:
            raise Fault("unsupported", "Use distinct module and package names.")
        names.add(name.lower())
    if depth and not initialized:
        raise Fault("unsupported", "Include __init__.py in each package.")


def source_files(root, loose=False):
    # Accept only literal local layouts. Never evaluate TOML as Python.
    if not isinstance(root, str) or not root.startswith("/"):
        raise Fault("invalid-entry", "Expected an absolute package directory.")
    files = {item[0]: item[1] for item in os.ilistdir(root)}
    if loose and "vis-extension.json" in files:
        raise Fault("unsupported", "Bind a package through its manifest.")
    if any(
        item in files
        for item in ("requirements.lock", "wheelhouse", "wheel-index", "requirements.txt")
    ):
        raise Fault("unsupported", "This worker cannot install dependencies.")
    if "pyproject.toml" not in files:
        return []
    if files["pyproject.toml"] != 0x8000:
        raise Fault("unsupported", "Use a regular project file.")
    with open(root + "/pyproject.toml", "rb") as file:
        data = file.read(4097)
    layouts = {
        '[tool.vis]\nsource_paths = ["src"]': ["src"],
        '[tool.vis]\nsource_paths = ["vendor"]': ["vendor"],
        '[tool.vis]\nsource_paths = ["src", "vendor"]': ["src", "vendor"],
    }
    paths = layouts.get(data.decode().replace("\r\n", "\n").strip())
    if len(data) > 4096 or not paths:
        raise Fault("unsupported", "Use only tool.vis source_paths with src, vendor or both.")
    names = set()
    for path in paths:
        if files.get(path) != 0x4000:
            raise Fault("unsupported", "Use regular source directories.")
        check_modules(root + "/" + path, names)
    return ["pyproject.toml"] + paths


def source_dirs(root, loose=False):
    return [root + "/" + path for path in source_files(root, loose)[1:]]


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
