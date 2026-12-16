VIS_BLOCK_DIR := $(USERMOD_DIR)
CFLAGS_USERMOD += -include $(VIS_BLOCK_DIR)/hook.h
SRC_USERMOD += $(VIS_BLOCK_DIR)/vis_block.c $(VIS_BLOCK_DIR)/control.c

# Keep both open(fd) and VfsPosix.open(fd, mode) behind the same guard.
$(BUILD)/extmod/vfs_posix_file.o: CFLAGS += -Dmp_vfs_posix_file_open=vis_file_open
$(BUILD)/extmod/vfs_posix_file.o: $(VIS_BLOCK_DIR)/micropython.mk
