"""Compile the trusted session implementation once for each native package."""

include("$(MPY_DIR)/ports/unix/variants/standard/manifest.py")
module("session.py")
module("vis_process.py", base_path="peer", target="subprocess.py")
module("adapter.py", base_path="peer")
module("declarations.py", base_path="peer")
