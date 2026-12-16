// Detach the wire before any guest code can read stdin or print to stdout.
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include "py/runtime.h"
#include <poll.h>

// A block can resume in a different task after each await. Poll only in
// its globals, never inside the scheduler or during a protocol write.
static _Thread_local int control_fd = -1;
static _Thread_local unsigned branches;
MP_REGISTER_ROOT_POINTER(mp_obj_t vis_scope);
MP_REGISTER_ROOT_POINTER(mp_obj_t vis_callback);

void vis_check_control(void) {
    if (control_fd >= 0 && MP_OBJ_FROM_PTR(mp_globals_get()) == MP_STATE_VM(vis_scope)
        && (++branches & 4095) == 0) {
        struct pollfd fd = { .fd = control_fd, .events = POLLIN };
        if (poll(&fd, 1, 0) > 0) {
            mp_call_function_0(MP_STATE_VM(vis_callback));
        }
    }
}

static mp_obj_t watch(mp_obj_t reader, mp_obj_t scope, mp_obj_t callback) {
    control_fd = mp_obj_get_int(reader);
    MP_STATE_VM(vis_scope) = scope;
    MP_STATE_VM(vis_callback) = callback;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(watch_obj, watch);

static mp_obj_t control_pipes(void) {
    int eof[2];
    if (pipe(eof) < 0) {
        mp_raise_OSError(errno);
    }
    close(eof[1]);
    int reader = fcntl(STDIN_FILENO, F_DUPFD_CLOEXEC, 3);
    int writer = fcntl(STDOUT_FILENO, F_DUPFD_CLOEXEC, 3);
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
    mp_obj_t pair[] = { MP_OBJ_NEW_SMALL_INT(reader), MP_OBJ_NEW_SMALL_INT(writer) };
    return mp_obj_new_tuple(2, pair);
}
static MP_DEFINE_CONST_FUN_OBJ_0(control_pipes_obj, control_pipes);

static const mp_rom_map_elem_t control_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vis) },
    { MP_ROM_QSTR(MP_QSTR_watch), MP_ROM_PTR(&watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_control_pipes), MP_ROM_PTR(&control_pipes_obj) },
};
static MP_DEFINE_CONST_DICT(control_globals, control_globals_table);
const mp_obj_module_t vis_control_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&control_globals,
};
MP_REGISTER_MODULE(MP_QSTR__vis, vis_control_module);
