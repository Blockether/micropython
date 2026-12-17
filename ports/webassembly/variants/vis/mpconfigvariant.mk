# The pyscript variant with the Vis language profile and session modules.
# Build mpy-cross with -DMICROPY_VIS_PROFILE=1 too, see examples/vis/README.md.

JSFLAGS += -s ALLOW_MEMORY_GROWTH

FROZEN_MANIFEST ?= $(VARIANT_DIR)/manifest.py
