"""Compile the trusted session implementation once for each native package."""

include("$(MPY_DIR)/ports/unix/variants/standard/manifest.py")
module("session.py")
module("adapter.py", base_path="peer")
module("declarations.py", base_path="peer")
