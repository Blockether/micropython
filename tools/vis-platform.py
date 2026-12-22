"""Run from the fork root with CPython 3.12 and a native MicroPython path."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys


CASES = (
    "extmod/vis_partial",
    "extmod/vis_ast_fstrings",
    "basics/vis_unicode_identifiers",
    "extmod/vis_ast_bytes",
    "extmod/vis_ast_names",
    "extmod/vis_ast_expressions34",
    "extmod/vis_ast_helpers34",
    "extmod/vis_ast_unparse34",
    "extmod/vis_comments_versions34",
    "extmod/vis_compound34",
    "extmod/vis_gather_cancel34",
    "extmod/vis_lexemes34",
    "basics/vis_python312",
    "extmod/ast_api",
    "extmod/vis_ast_expressions",
    "extmod/vis_ast_statements",
    "extmod/vis_env_parity",
    "basics/vis_matmul_dispatch",
    "extmod/vis_ast_strings",
    "extmod/vis_async_block",
    "extmod/vis_asyncio_results",
    "extmod/vis_gather",
    "extmod/vis_checkpoint_aliases",
    "extmod/vis_metadata",
    "extmod/vis_vars",
    "extmod/vis_windows_resources",
    "basics/vis_closure_attrs",
    "basics/vis_dict_mapping",
    "basics/vis_format",
    "basics/vis_import_children",
    "basics/vis_module_dir",
    "extmod/vis_ast_literals",
    "extmod/vis_importlib",
    "extmod/vis_instance_print",
    "basics/vis_dict_eval_order",
    "basics/vis_duplicate_kwargs",
    "basics/vis_generic_bases",
    "basics/vis_match_captures",
    "basics/vis_match_mapping_keys",
    "basics/vis_match_subclasses",
    "basics/vis_restored_builtin",
    "basics/vis_unpack",
    "extmod/vis_cached_property_frozen",
    "extmod/vis_json_control_escapes",
    "extmod/vis_json_decimal",
    "extmod/vis_json_wide",
    "extmod/vis_parity",
    "basics/slice_key_vis",
    "basics/dict_small_vis",
    "extmod/json_unicode_vis",
    "extmod/re_quant_atoms",
    "extmod/re_quant_vis",
    "extmod/json_strict_vis",
    "basics/dict_unpack",
    "basics/display_unpack",
    "basics/fun_annotations_star",
    "basics/fun_posonly",
    "basics/fun_posonly_vis",
    "basics/match_case",
    "basics/set_unpack",
    "basics/with_parens",
    "extmod/asyncio_to_thread",
    "extmod/json_ensure_ascii",
    "extmod/re_named_groups",
    "extmod/typing_runtime",
    "extmod/type_alias_vis",
    "extmod/functools_vis",
    "extmod/aclosing_vis",
    "extmod/inspect_vis",
    "basics/exception_shared_base",
    "basics/str_remove_affix",
    "basics/zip_strict_vis",
    "import/importlib_module",
)


def run(exe, *args):
    try:
        return subprocess.check_output(
            [exe, "-X", "heapsize=32m", *args], encoding="utf-8", timeout=20
        )
    except subprocess.CalledProcessError as error:
        print(error.stdout, file=sys.stderr)
        raise


def check(exe, expected, *args):
    actual = run(exe, *args)
    if actual == "SKIP\n" or actual != expected:
        raise SystemExit(f"{args}: expected {expected!r}, got {actual!r}")
    print("pass", *args)


def check_peer(exe):
    check(exe, "peer ok\n", "examples/vis/peer/test_peer.py")
    check(exe, "fold spans ok\n", "examples/vis/peer/test_fold_span.py")
    check(sys.executable, "", "examples/vis/peer/test_interrupt.py", exe)


def check_home(exe):
    with TemporaryDirectory() as root:
        home = Path(root) / "Dom Ż"
        home.mkdir()
        (home / "probe.txt").write_text("session-home", encoding="utf-8")
        code = "from pathlib import Path; print(Path('~/probe.txt').expanduser().read_text())"
        actual = subprocess.check_output(
            [exe, "-c", code], env=dict(os.environ, HOME=str(home), USERPROFILE=str(home)),
            encoding="utf-8", timeout=20,
        )
        if actual != "session-home\n":
            raise SystemExit(f"Unexpected home probe: {actual!r}")


def main(exe):
    check_home(exe)
    check(exe, sys.platform + "\n", "-c", "import sys; print(sys.platform)")
    check(exe, "42\n", "-c", "import asyncio; await asyncio.sleep(0); print(42)")
    check(exe, "session ok\n", "examples/vis/test_session.py")
    for case in CASES:
        path = f"tests/{case}.py"
        fixture = Path(path + ".exp")
        if fixture.exists():
            expected = fixture.read_text(encoding="utf-8")
        else:
            expected = run(sys.executable, "-X", "utf8", path)
        check(exe, expected, path)
    # CPython 3.11 can lose the key during the reentrant equality check.
    check(exe, "ok\n", "tests/basics/order_vis.py")
    # These probes target the 3.12 grammar even on a 3.11 build host.
    for case in ("vis_ast_comments", "vis_ast_versions"):
        check(exe, "ok\n", f"tests/extmod/{case}.py")
    check_peer(exe)
    check(exe, "", "examples/vis/peer/test_process_bridge.py")
    check(exe, "", "examples/vis/peer/test_subprocess.py")
    path = "tests/extmod/vis_peer_output.py"
    check(exe, run(sys.executable, "-X", "utf8", path), path)
    check(sys.executable, "", "examples/vis/test_notices.py", str(Path(exe).parent))
    check(exe, "", "examples/vis/peer/test_declarations.py")
    if sys.platform == "win32":
        check(sys.executable, "", "ports/windows/test_vis_pipes.py", exe)
        check(exe, "native threads ok\n", "ports/windows/test_threads.py")
    else:
        check(sys.executable, "", "examples/vis/peer/test_drain.py", exe)
        check(sys.executable, "", "examples/vis/peer/test_task_lifetime.py", exe)
        for case in (
            "vis_environ",
            "vis_thread_shutdown",
            "ast_vis",
            "collections_abc_vis",
            "contextvars_vis",
            "dataclasses_runtime",
            "threading_vis",
            "typing_records",
            "weakref_vis",
        ):
            path = f"tests/extmod/{case}.py"
            check(exe, run(sys.executable, "-X", "utf8", path), path)


if __name__ == "__main__":
    main(sys.argv[1])
