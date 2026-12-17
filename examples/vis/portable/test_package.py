"""Exercise the staged package command, including fail-closed declaration checks."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1]).resolve()
example = Path(sys.argv[2]).resolve()
manifest = json.loads((root / "vis-runtime.json").read_text())
cmd = [arg.replace("${runtime_dir}", str(root)) for arg in manifest["commands"]["package"]]
cmd[0] = str(root / cmd[0])


def ask(op, **extra):
    data = {"implementation": "extension.py", **extra}
    return json.loads(
        subprocess.check_output([*cmd, op], input=json.dumps(data).encode(), timeout=10)
    )


declaration = json.loads((example / "vis-extension.json").read_text())
assert not ask("inspect", declaration=declaration)["ok"]
declaration["implementations"] = {"micropython": "extension.py"}
assert ask("inspect", declaration=declaration) == {"ok": True, "problems": []}
assert ask("files") == {"ok": True, "paths": ["extension.py"]}
assert ask("prepare") == {"ok": True, "artifacts": [], "prepared": {}}
assert not ask("files", implementation="../extension.py")["ok"]
declaration["dependencies"] = ["native-wheel"]
assert not ask("inspect", declaration=declaration)["ok"]
with tempfile.TemporaryDirectory() as root:
    project = Path(root) / "pyproject.toml"
    project.write_text('[tool.vis]\nsource_paths = ["src"]\n')
    (Path(root) / "src").mkdir()
    del declaration["dependencies"]
    assert ask("inspect", root=root, declaration=declaration)["ok"]
    assert ask("files", root=root) == {
        "ok": True,
        "paths": ["extension.py", "pyproject.toml", "src"],
    }
    binary = Path(root) / "src/module.mpy"
    binary.write_bytes(b"not Python source")
    assert not ask("inspect", root=root, declaration=declaration)["ok"]
    assert not ask("files", root=root)["ok"]
    assert not ask("prepare", snapshot=root)["ok"]
    binary.unlink()
    for metadata in (
        '[tool.vis]\nsource_paths = ["../escape"]',
        '[project]\ndependencies = ["wheel"]',
    ):
        project.write_text(metadata)
        assert not ask("files", root=root)["ok"]
        assert not ask("prepare", snapshot=root)["ok"]

with tempfile.TemporaryDirectory() as root:
    project = Path(root) / "pyproject.toml"
    vendor = Path(root) / "vendor"
    dep = vendor / "local_dep"
    dep.mkdir(parents=True)
    (dep / "__init__.py").write_text('raise RuntimeError("never import during inspection")\n')
    (dep / "helper.py").write_text("value = 42\n")
    project.write_text('[tool.vis]\nsource_paths = ["vendor"]\n')
    assert ask("files", root=root) == {
        "ok": True,
        "paths": ["extension.py", "pyproject.toml", "vendor"],
    }
    src = Path(root) / "src"
    src.mkdir()
    project.write_text('[tool.vis]\nsource_paths = ["src", "vendor"]\n')
    assert ask("inspect", root=root, declaration=declaration)["ok"]
    assert ask("files", root=root)["paths"] == ["extension.py", "pyproject.toml", "src", "vendor"]
    assert ask("prepare", snapshot=root) == {"ok": True, "artifacts": [], "prepared": {}}

    (dep / "__init__.py").write_text("from .helper import value\n")
    (src / "consumer.py").write_text("from local_dep import value\n")
    probe = (
        "import sys; sys.path[:] = [sys.argv[1], '.frozen']; "
        "from package import source_dirs; sys.path.extend(source_dirs(sys.argv[2])); "
        "import consumer; print(consumer.value)"
    )
    args = [*cmd[:-1], "-c", probe, str(Path(cmd[-1]).parent), root]
    assert subprocess.check_output(args, timeout=10).strip() == b"42"

    def rejected():
        assert not ask("inspect", root=root, declaration=declaration)["ok"]
        assert not ask("files", root=root)["ok"]
        assert not ask("prepare", snapshot=root)["ok"]

    for item in (
        src / "local_dep.py",
        vendor / "local_dep.py",
        dep / "native.so",
        dep / "bytecode.mpy",
        vendor / "binary.whl",
        Path(root) / "requirements.lock",
        Path(root) / "requirements.txt",
    ):
        item.write_text("https://example.invalid/dep.whl")
        rejected()
        item.unlink()
    link = vendor / "outside.py"
    link.symlink_to(project)
    rejected()
    link.unlink()
    (dep / "__init__.py").unlink()
    rejected()
    (dep / "__init__.py").touch()
    project.write_text('[tool.vis]\nsource_paths = ["src", "https://example.invalid"]\n')
    rejected()
print("package ok")
