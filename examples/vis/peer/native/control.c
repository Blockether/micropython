// Detach the wire before any guest code can read stdin or print to stdout.
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include "py/runtime.h"
#ifdef _WIN32
#include <io.h>
#include <windows.h>
#else
#include <poll.h>
#endif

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
    return mp_obj_new_bool(readable(mp_obj_get_int(reader)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ready_obj, ready);

void vis_check_control(void) {
    if (control_fd >= 0 && MP_OBJ_FROM_PTR(mp_globals_get()) == MP_STATE_VM(vis_scope)
        && (++branches & 4095) == 0 && readable(control_fd)) {
        mp_call_function_0(MP_STATE_VM(vis_callback));
    }
}

static mp_obj_t watch(mp_obj_t reader, mp_obj_t scope, mp_obj_t callback) {
    control_fd = mp_obj_get_int(reader);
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
    mp_obj_t pair[] = { MP_OBJ_NEW_SMALL_INT(reader), MP_OBJ_NEW_SMALL_INT(writer) };
    return mp_obj_new_tuple(2, pair);
}
static MP_DEFINE_CONST_FUN_OBJ_0(control_pipes_obj, control_pipes);

static const mp_rom_map_elem_t control_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vis) },
    { MP_ROM_QSTR(MP_QSTR_ready), MP_ROM_PTR(&ready_obj) },
    { MP_ROM_QSTR(MP_QSTR_watch), MP_ROM_PTR(&watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_control_pipes), MP_ROM_PTR(&control_pipes_obj) },
};
static MP_DEFINE_CONST_DICT(control_globals, control_globals_table);
const mp_obj_module_t vis_control_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&control_globals,
};
MP_REGISTER_MODULE(MP_QSTR__vis, vis_control_module);
