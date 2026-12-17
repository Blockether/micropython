# requires: vis-profile

import sys
from pathlib import Path, PurePosixPath
from importlib import resources

# Exercise drive paths even when the test host is POSIX.
mp = sys.implementation.name == "micropython"
if mp:
    Path._windows = True
if mp or sys.platform == "win32":
    folder = Path(r"D:\work\tests")
    assert folder.is_absolute()
    assert folder.parent.parent.as_posix() == "D:/"
    assert folder.resolve().as_posix() == "D:/work/tests"
    assert (folder / "C:/data").as_posix() == "C:/data"
    assert not PurePosixPath("D:/data").is_absolute()
    assert Path(r"\\host\share\pkg").parent.as_posix() == "//host/share/"
    if mp:

        class Package:
            __path__ = str(folder / "import" / "pkg")

        root = resources.files(Package)
        assert root._path.as_posix() == "D:/work/tests/import/pkg"
        for path in (r"..\data", r"dir\..\data", r"\data", "C:/data", "C:data"):
            try:
                root.joinpath(path)
            except ValueError:
                continue
            raise AssertionError(path)

print("ok")
