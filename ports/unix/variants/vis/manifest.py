include("$(PORT_DIR)/variants/manifest.py")

module("ast.py", base_path="$(MPY_DIR)/extmod/vis")
module("ast_tokens.py", base_path="$(MPY_DIR)/extmod/vis")
module("ast_expressions.py", base_path="$(MPY_DIR)/extmod/vis")
module("ast_parser.py", base_path="$(MPY_DIR)/extmod/vis")
module("ast_unparse.py", base_path="$(MPY_DIR)/extmod/vis")
module("ast_comments.py", base_path="$(MPY_DIR)/extmod/vis")
module("ast_versions.py", base_path="$(MPY_DIR)/extmod/vis")
module("dataclasses.py", base_path="$(MPY_DIR)/extmod/vis")
module("collections/abc.py", base_path="$(MPY_DIR)/extmod/vis")
package("importlib", base_path="$(MPY_DIR)/extmod/vis")
module("typing.py", base_path="$(MPY_DIR)/extmod/vis")
module("contextvars.py", base_path="$(MPY_DIR)/extmod/vis")
module("weakref.py", base_path="$(MPY_DIR)/extmod/vis")
module("threading.py", base_path="$(MPY_DIR)/extmod/vis")
module("os/__init__.py", base_path="$(MPY_DIR)/extmod/vis")

# The upstream asyncio files with the Vis scheduler, helpers and exports on top.
package(
    "asyncio",
    ("event.py", "lock.py", "queue.py", "stream.py"),
    base_path="$(MPY_DIR)/extmod",
    opt=3,
)
package(
    "asyncio", ("__init__.py", "core.py", "funcs.py"), base_path="$(MPY_DIR)/extmod/vis", opt=3
)
module("asyncio/uasyncio.py", base_path="$(MPY_DIR)/extmod", target="uasyncio.py", opt=3)

require("__future__")
require("base64")
require("ucontextlib")
require("collections")
module(
    "contextlib.py", base_path="$(MPY_LIB_DIR)/python-stdlib/contextlib", target="_contextlib.py"
)
module("contextlib.py", base_path="$(MPY_DIR)/extmod/vis")
module("functools.py", base_path="$(MPY_LIB_DIR)/python-stdlib/functools", target="_functools.py")
module("functools.py", base_path="$(MPY_DIR)/extmod/vis")
module("inspect.py", base_path="$(MPY_DIR)/extmod/vis")
module("pathlib.py", base_path="$(MPY_DIR)/extmod/vis")
require("traceback")
module("types.py", base_path="$(MPY_LIB_DIR)/python-stdlib/types", target="_types.py")
module("types.py", base_path="$(MPY_DIR)/extmod/vis")
require("uuid")
require("keyword")
