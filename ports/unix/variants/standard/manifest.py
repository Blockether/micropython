include("$(PORT_DIR)/variants/manifest.py")

module("importlib.py", base_path="$(MPY_DIR)/extmod")
module("typing.py", base_path="$(MPY_DIR)/extmod")

include("$(MPY_DIR)/extmod/asyncio")

require("__future__")
require("base64")
require("contextlib")
require("functools")
require("inspect")
require("pathlib")
require("threading")
require("traceback")
require("types")
