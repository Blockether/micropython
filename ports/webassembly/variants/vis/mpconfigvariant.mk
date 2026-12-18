# The pyscript variant with the Vis language profile and session modules.
# Build mpy-cross with -DMICROPY_VIS_PROFILE=1 too, see examples/vis/README.md.

JSFLAGS += -s ALLOW_MEMORY_GROWTH

FROZEN_MANIFEST ?= $(VARIANT_DIR)/manifest.py

# The C parser and tokenizer for ast.parse (_vis_pegen, _vis_tokens).
# ast_parser.py keeps its Python rules as the fallback.
USER_C_MODULES += $(TOP)/examples/vis/peer/pegen

# The stack check measures the linear stack, but V8 overflows its own native
# stack first. A limit above 32k lets plain Python recursion crash V8, so the
# C parser stops at ~150 levels of nesting.
VIS_STACK_SIZE ?= 1048576
VIS_CSTACK_LIMIT ?= 32768
JSFLAGS += -s STACK_SIZE=$(VIS_STACK_SIZE)
CFLAGS += -DCSTACK_SIZE=$(VIS_CSTACK_LIMIT)
