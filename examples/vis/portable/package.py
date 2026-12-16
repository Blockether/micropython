"""Validate the portable extension contract without importing guest code."""
import json
import sys
from adapter import Fault, check_declaration


def package(op, request):
    if request.get("implementation") != "extension.py":
        raise Fault("unsupported", "Expected extension.py")
    if op == "inspect":
        declaration = request["declaration"]
        check_declaration(declaration)
        if declaration["implementations"].get("micropython") != "extension.py":
            raise Fault("unsupported", "Declare a portable implementation explicitly.")
        return {"problems": []}
    if op == "files":
        return {"paths": ["extension.py"]}
    if op == "prepare":
        return {"artifacts": [], "prepared": {}}
    raise Fault("unsupported", "Unknown package operation")


def main():
    try:
        result = package(sys.argv[1], json.loads(sys.stdin.read(1 << 20)))
        result["ok"] = True
    except Fault as error:
        result = {"ok": False, "error": {"code": error.args[0], "message": error.args[1]}}
    except (ValueError, KeyError, TypeError, AttributeError):
        result = {"ok": False, "error": {"code": "invalid", "message": "Invalid package request"}}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
