"""Fail when the generated parsers differ from what generate.py writes now."""

from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILES = ("extmod/vis/ast_parser.py", "examples/vis/peer/pegen/ast_parser.c")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, HERE / "generate.py", tmp], check=True)
        for name in FILES:
            if (Path(tmp) / name).read_text() != (ROOT / name).read_text():
                sys.exit(f"{name} is stale: run python3.12 tools/vis-pegen/generate.py")
    print("generated parsers are current")


if __name__ == "__main__":
    main()
