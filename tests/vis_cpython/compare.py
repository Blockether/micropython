"""Run python3.12 tests/vis_cpython/compare.py PATH_TO_MICROPYTHON [--locations]."""

import argparse
import ast
import json
from collections import Counter
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
DRIVER = runpy.run_path(str(HERE.parents[1] / "tools/vis-ast.py"))["DRIVER"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe")
    parser.add_argument("--locations", action="store_true")
    args = parser.parse_args()
    if sys.implementation.name != "cpython" or sys.version_info[:3] != (3, 12, 12):
        parser.error("use CPython 3.12.12")
    cases = [json.loads(line) for line in (HERE / "cases.jsonl").read_text().splitlines()]
    if not cases:
        parser.error("empty corpus")
    requests = "".join(
        json.dumps([row["mode"], row["source"], args.locations, False]) + "\n" for row in cases
    )
    output = subprocess.run(
        [args.exe, "-X", "heapsize=32m", "-c", DRIVER],
        input=requests,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=True,
    )
    failures = Counter()
    for row, line in zip(cases, output.stdout.split("\n")[:-1], strict=True):
        tree = ast.parse(row["source"], mode=row["mode"], type_comments=True)
        expected = ast.dump(tree, include_attributes=args.locations)
        response = json.loads(line)
        if response == [expected]:
            continue
        actual = response[0] if response else "SyntaxError"
        index = next(
            (i for i, (x, y) in enumerate(zip(expected, actual)) if x != y),
            min(len(expected), len(actual)),
        )
        reason = (
            "dump"
            if actual.startswith(("Module(", "Expression(", "Interactive("))
            else actual.split(":")[0]
        )
        failures[row["origin"].split(":")[0], reason] += 1
        print(
            row["origin"],
            repr(row["source"][:72]),
            expected[index : index + 60],
            "!=",
            actual[index : index + 60],
        )
    for key, count in failures.most_common():
        print(*key, count)
    print(len(cases) - failures.total(), "passed;", failures.total(), "failed")
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
