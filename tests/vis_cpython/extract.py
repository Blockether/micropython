"""Regenerate with python3.12 tests/vis_cpython/extract.py PATH_TO_CPYTHON_GIT.

Data adapted from CPython v3.12.12 (see LICENSE). Only parse upstream files.
"""

import ast
import json
from pathlib import Path
import subprocess
import sys
import textwrap

HERE = Path(__file__).resolve().parent
REV = "4a5632fbf9bf59477c540e3f53fa7cdbeea3e3f5"


def read(path):
    return subprocess.check_output(["git", "-C", sys.argv[1], "show", f"{REV}:{path}"]).decode()


def snippets(path):
    source = read("Lib/test/" + path)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            mode = {
                "exec_tests": "exec",
                "single_tests": "single",
                "eval_tests": "eval",
                "VALID_UNDERSCORE_LITERALS": "eval",
            }.get(name)
            if mode:
                for item in node.value.elts:
                    yield item, mode, ast.literal_eval(item)
        if (
            path == "test_grammar.py"
            and isinstance(node, ast.FunctionDef)
            and node.name.startswith("test_")
        ):
            yield node, "exec", textwrap.dedent(ast.get_source_segment(source, node, padded=True))
        if not isinstance(node, ast.Call) or not node.args:
            continue
        fn = ast.unparse(node.func)
        if fn not in ("ast.parse", "eval", "exec", "compile"):
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            mode = "eval" if fn == "eval" else "exec"
            if len(node.args) >= 3:
                mode = getattr(node.args[2], "value", None)
            for kw in node.keywords:
                if kw.arg == "mode":
                    mode = getattr(kw.value, "value", None)
            if mode in ("eval", "exec", "single"):
                yield arg, mode, arg.value


def main():
    if sys.implementation.name != "cpython" or sys.version_info[:3] != (3, 12, 12):
        sys.exit("use CPython 3.12.12")
    cases = {}
    for path in ("test_ast/snippets.py", "test_ast/test_ast.py", "test_grammar.py"):
        for node, mode, source in snippets(path):
            try:
                ast.parse(source, mode=mode, type_comments=True)
            except SyntaxError:
                continue
            origin = f"{path}:{node.lineno}"
            cases.setdefault((mode, source), dict(origin=origin, mode=mode, source=source))
    (HERE / "cases.jsonl").write_text("".join(json.dumps(row) + "\n" for row in cases.values()))
    (HERE / "LICENSE").write_text(read("LICENSE"))


if __name__ == "__main__":
    main()
