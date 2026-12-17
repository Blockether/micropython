# requires: vis-profile

from pathlib import Path

assert Path("dir/file.py").with_name("_data") == Path("dir/_data")
assert Path("/file").with_name("new") == Path("/new")
for base, name in (("/", "new"), (".", "new"), ("file", ""), ("file", "."), ("file", "a/b")):
    try:
        Path(base).with_name(name)
    except ValueError:
        continue
    raise AssertionError(name)

from pathlib import PurePath, PurePosixPath

p = Path("/a/./b//file.py")
assert isinstance(p, PurePath)
assert p.parts == ("/", "a", "b", "file.py")
assert p.parents[1] == Path("/a")
assert p.is_absolute() and not PurePosixPath("a").is_absolute()
assert p.is_relative_to("/a") and not p.is_relative_to("/a/b/f")
assert p.relative_to("/a").as_posix() == "b/file.py"
assert Path("/a").joinpath("b", "file.py") == p
assert Path("a.b/.env").suffix == ""
assert Path("a.b/file").with_suffix(".py") == Path("a.b/file.py")
assert len({p, Path(str(p))}) == 1
assert sorted([Path("b"), Path("a")])[0] == Path("a")
assert Path(".").resolve() == Path.cwd()
assert Path.cwd().is_dir()
assert all(isinstance(item, Path) for item in Path(".").iterdir())
assert not Path("__pathlib_vis_missing__").exists()
print("ok")
