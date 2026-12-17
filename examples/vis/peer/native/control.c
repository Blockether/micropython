// Detach the wire before any guest code can read stdin or print to stdout.
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include "py/runtime.h"
#include "extmod/vfs_posix.h"
#ifdef _WIN32
#include <io.h>
#include <windows.h>
#else
#include <poll.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include "py/stream.h"
#endif

// Only the session build routes VFS opens through here. Attach each end
// once during startup; guest files must be opened by path under the jail.
static int input_fd = -1;
static int output_fd = -1;
static bool input_attached;
static bool output_attached;

static void require_owner(void) {
    if (!mp_thread_is_main_thread()) {
        mp_raise_OSError(EPERM);
    }
}

mp_obj_t vis_file_open(const mp_obj_type_t *type, mp_obj_t file, mp_obj_t mode);

mp_obj_t mp_vfs_posix_file_open(const mp_obj_type_t *type, mp_obj_t file, mp_obj_t mode) {
    if (input_fd >= 0 && mp_obj_is_small_int(file)) {
        require_owner();
        mp_int_t fd = MP_OBJ_SMALL_INT_VALUE(file);
        if (fd == input_fd && !input_attached) {
            input_attached = true;
        } else if (fd == output_fd && !output_attached) {
            output_attached = true;
        } else {
            mp_raise_OSError(EPERM);
        }
    }
    mp_obj_t stream = vis_file_open(type, file, mode);
    #ifndef _WIN32
    if (input_fd >= 0 && !mp_obj_is_small_int(file)) {
        // Check the opened object, not the spelling of a /dev/fd or procfs
        // alias. The launcher jail remains responsible for path access.
        int err = 0;
        int fd = mp_get_stream(stream)->ioctl(stream, MP_STREAM_GET_FILENO, 0, &err);
        struct stat opened;
        if (fd < 0 || fstat(fd, &opened) < 0) {
            mp_stream_close(stream);
            mp_raise_OSError(EPERM);
        }
        const int reserved[] = { input_fd, output_fd };
        for (size_t i = 0; i < MP_ARRAY_SIZE(reserved); ++i) {
            struct stat wire;
            if (fstat(reserved[i], &wire) < 0
                || (opened.st_dev == wire.st_dev && opened.st_ino == wire.st_ino)) {
                mp_stream_close(stream);
                mp_raise_OSError(EPERM);
            }
        }
    }
    #endif
    return stream;
}

static mp_obj_t check_owner(void) {
    require_owner();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(check_owner_obj, check_owner);

// A block can resume in a different task after each await. Poll only in
// its globals, never inside the scheduler or during a protocol write.
static _Thread_local int control_fd = -1;
static _Thread_local unsigned branches;
MP_REGISTER_ROOT_POINTER(mp_obj_t vis_scope);
MP_REGISTER_ROOT_POINTER(mp_obj_t vis_callback);

static bool readable(int reader) {
    #ifdef _WIN32
    DWORD available;
    // A broken pipe is also ready: let the next read report EOF.
    return !PeekNamedPipe((HANDLE)_get_osfhandle(reader), NULL, 0, NULL, &available, NULL)
           || available != 0;
    #else
    struct pollfd fd = { .fd = reader, .events = POLLIN };
    return poll(&fd, 1, 0) > 0;
    #endif
}

static mp_obj_t ready(mp_obj_t reader) {
    require_owner();
    if (input_fd < 0 || mp_obj_get_int(reader) != input_fd) {
        mp_raise_OSError(EPERM);
    }
    return mp_obj_new_bool(readable(input_fd));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ready_obj, ready);

void vis_check_control(void) {
    if (control_fd >= 0 && MP_OBJ_FROM_PTR(mp_globals_get()) == MP_STATE_VM(vis_scope)
        && (++branches & 4095) == 0 && readable(control_fd)) {
        mp_call_function_0(MP_STATE_VM(vis_callback));
    }
}

static mp_obj_t watch(mp_obj_t reader, mp_obj_t scope, mp_obj_t callback) {
    require_owner();
    mp_int_t fd = mp_obj_get_int(reader);
    if (fd != -1 && fd != input_fd) {
        mp_raise_OSError(EPERM);
    }
    control_fd = fd;
    MP_STATE_VM(vis_scope) = scope;
    MP_STATE_VM(vis_callback) = callback;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(watch_obj, watch);

#ifdef _WIN32
static int duplicate_pipe(int fd, int mode) {
    HANDLE process = GetCurrentProcess();
    HANDLE copy;
    if (!DuplicateHandle(process, (HANDLE)_get_osfhandle(fd), process, &copy, 0, FALSE, DUPLICATE_SAME_ACCESS)) {
        errno = EIO;
        return -1;
    }
    int result = _open_osfhandle((intptr_t)copy, mode | _O_BINARY | _O_NOINHERIT);
    if (result < 0) {
        CloseHandle(copy);
    }
    return result;
}
#endif

static mp_obj_t control_pipes(void) {
    require_owner();
    if (input_fd >= 0) {
        mp_raise_OSError(EPERM);
    }
    int eof[2];
    #ifdef _WIN32
    int ret = _pipe(eof, 256, _O_BINARY | _O_NOINHERIT);
    #else
    int ret = pipe(eof);
    #endif
    if (ret < 0) {
        mp_raise_OSError(errno);
    }
    close(eof[1]);
    #ifdef _WIN32
    int reader = duplicate_pipe(STDIN_FILENO, _O_RDONLY);
    int writer = duplicate_pipe(STDOUT_FILENO, _O_WRONLY);
    #else
    int reader = fcntl(STDIN_FILENO, F_DUPFD_CLOEXEC, 3);
    int writer = fcntl(STDOUT_FILENO, F_DUPFD_CLOEXEC, 3);
    #endif
    if (reader < 0 || writer < 0 || dup2(eof[0], STDIN_FILENO) < 0
        || dup2(STDERR_FILENO, STDOUT_FILENO) < 0) {
        int err = errno;
        close(eof[0]);
        if (reader >= 0) {
            close(reader);
        }
        if (writer >= 0) {
            close(writer);
        }
        mp_raise_OSError(err);
    }
    close(eof[0]);
    #ifdef _WIN32
    // Keep Win32 consumers of the standard handles off the wire too.
    if (!SetStdHandle(STD_INPUT_HANDLE, (HANDLE)_get_osfhandle(STDIN_FILENO))
        || !SetStdHandle(STD_OUTPUT_HANDLE, (HANDLE)_get_osfhandle(STDOUT_FILENO))) {
        close(reader);
        close(writer);
        mp_raise_OSError(EIO);
    }
    #endif
    input_fd = reader;
    output_fd = writer;
    mp_obj_t pair[] = { MP_OBJ_NEW_SMALL_INT(reader), MP_OBJ_NEW_SMALL_INT(writer) };
    return mp_obj_new_tuple(2, pair);
}
static MP_DEFINE_CONST_FUN_OBJ_0(control_pipes_obj, control_pipes);

#ifndef _WIN32
// Hand descriptors to the gateway for one launch that names pass_fds. One
// datagram: an 8-byte little-endian sequence and SCM_RIGHTS in list order.
#define VIS_MAX_PASS_FDS 64
static mp_obj_t send_fds(mp_obj_t channel_in, mp_obj_t seq_in, mp_obj_t fds_in) {
    require_owner();
    int channel = mp_obj_get_int(channel_in);
    mp_int_t seq = mp_obj_get_int(seq_in);
    size_t count;
    mp_obj_t *items;
    mp_obj_get_array(fds_in, &count, &items);
    if (channel < 0 || seq <= 0 || count == 0 || count > VIS_MAX_PASS_FDS) {
        mp_raise_ValueError(MP_ERROR_TEXT("invalid descriptor handoff"));
    }
    int fds[VIS_MAX_PASS_FDS];
    for (size_t i = 0; i < count; ++i) {
        mp_int_t fd = mp_obj_get_int(items[i]);
        if (fd < 0 || fd > 0x7fffffff) {
            mp_raise_ValueError(MP_ERROR_TEXT("invalid descriptor"));
        }
        fds[i] = (int)fd;
    }
    uint8_t payload[8];
    uint64_t value = (uint64_t)seq;
    for (size_t i = 0; i < sizeof(payload); ++i) {
        payload[i] = (uint8_t)(value >> (8 * i));
    }
    union {
        struct cmsghdr align;
        char bytes[CMSG_SPACE(sizeof(int) * VIS_MAX_PASS_FDS)];
    } control;
    memset(&control, 0, sizeof(control));
    struct iovec iov = { .iov_base = payload, .iov_len = sizeof(payload) };
    struct msghdr message = {
        .msg_iov = &iov,
        .msg_iovlen = 1,
        .msg_control = control.bytes,
        .msg_controllen = CMSG_SPACE(sizeof(int) * count),
    };
    struct cmsghdr *header = CMSG_FIRSTHDR(&message);
    header->cmsg_level = SOL_SOCKET;
    header->cmsg_type = SCM_RIGHTS;
    header->cmsg_len = CMSG_LEN(sizeof(int) * count);
    memcpy(CMSG_DATA(header), fds, sizeof(int) * count);
    #ifdef MSG_NOSIGNAL
    int flags = MSG_NOSIGNAL;
    #else
    int flags = 0;
    #endif
    ssize_t sent;
    do {
        sent = sendmsg(channel, &message, flags);
    } while (sent < 0 && errno == EINTR);
    if (sent < 0) {
        mp_raise_OSError(errno);
    }
    if (sent != (ssize_t)sizeof(payload)) {
        mp_raise_OSError(EIO);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(send_fds_obj, send_fds);
#endif

static const mp_rom_map_elem_t control_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vis) },
    { MP_ROM_QSTR(MP_QSTR_check_owner), MP_ROM_PTR(&check_owner_obj) },
    { MP_ROM_QSTR(MP_QSTR_ready), MP_ROM_PTR(&ready_obj) },
    { MP_ROM_QSTR(MP_QSTR_watch), MP_ROM_PTR(&watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_control_pipes), MP_ROM_PTR(&control_pipes_obj) },
    #ifndef _WIN32
    { MP_ROM_QSTR(MP_QSTR_send_fds), MP_ROM_PTR(&send_fds_obj) },
    #endif
};
static MP_DEFINE_CONST_DICT(control_globals, control_globals_table);
const mp_obj_module_t vis_control_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&control_globals,
};
MP_REGISTER_MODULE(MP_QSTR__vis, vis_control_module);
