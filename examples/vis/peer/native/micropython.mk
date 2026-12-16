VIS_BLOCK_DIR := $(USERMOD_DIR)
CFLAGS_USERMOD += -include $(VIS_BLOCK_DIR)/hook.h
SRC_USERMOD += $(VIS_BLOCK_DIR)/vis_block.c $(VIS_BLOCK_DIR)/control.c
