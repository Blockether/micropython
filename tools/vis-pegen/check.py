"""Fail when extmod/vis/ast_parser.py differs from what generate.py writes now."""

from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TARGET = HERE.parents[1] / "extmod/vis/ast_parser.py"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "ast_parser.py"
        subprocess.run([sys.executable, HERE / "generate.py", out], check=True)
        if out.read_text() != TARGET.read_text():
            sys.exit(f"{TARGET} is stale: run python3.12 tools/vis-pegen/generate.py")
    print("extmod/vis/ast_parser.py is current")


if __name__ == "__main__":
    main()
