# requires: vis-profile

import sys
from pathlib import Path
from importlib import metadata, resources

here = Path(__file__).absolute().parent
sys.path.insert(0, str(here))
sys.path.insert(0, str(here.parent / "import"))
expected = ["first>=1", 'second; python_version >= "3.10"']
assert metadata.requires("vis-deps") == expected
assert metadata.distribution("VIS_deps").requires == expected
assert metadata.requires("vis-probe") is None

import pkg

for anchor in (pkg, "pkg"):
    root = resources.files(anchor)
    assert root.is_dir()
    assert "mod.py" in [item.name for item in root.iterdir()]
    child = root / "mod.py"
    assert child.is_file() and not child.is_dir()
    assert "def foo" in child.read_text(encoding="utf-8")
    with child.open("rb") as stream:
        assert stream.read() == root.joinpath("mod.py").read_bytes()
    assert not (root / "missing").is_file()

if sys.implementation.name == "micropython":
    assert not hasattr(child, "write_text")
    for path in ("../data", "dir/../../data", "/data", "a\x00b"):
        try:
            root.joinpath(path)
        except ValueError:
            continue
        raise AssertionError(path)
    try:
        root.open("r+")
    except ValueError:
        pass
    else:
        raise AssertionError("write access")
print("ok")
