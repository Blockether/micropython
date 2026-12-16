"""Check a staged native package with CPython: test_notices.py PACKAGE_DIR."""

from pathlib import Path
import sys


def check(package):
    root = Path(__file__).resolve().parents[2]
    licenses = package / "licenses"
    assert (package / "LICENSE").read_bytes() == (root / "LICENSE").read_bytes()
    for component in ("micropython-lib", "mbedtls"):
        notice = licenses / (component + ".txt")
        if component == "mbedtls" and (package / "micropython.exe").is_file():
            assert not notice.exists()
        else:
            assert notice.read_bytes() == (root / "lib" / component / "LICENSE").read_bytes()
    common = (licenses / "common.txt").read_text(encoding="utf-8")
    for name in ("Russ Cox", "Paul Sokolovsky", "Simon Tatham", "Joergen Ibsen"):
        assert name in common, name
    if (package / "micropython.exe").is_file():
        assert "Brad Conte" in (licenses / "windows.txt").read_text(encoding="utf-8")
    else:
        unix = (licenses / "unix.txt").read_text(encoding="utf-8")
        for name in ("littlefs", "University of California", "ChaN", "Apache-2.0"):
            assert name in unix, name


if __name__ == "__main__":
    check(Path(sys.argv[1]))
