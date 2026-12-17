/*
 * This file is part of the MicroPython project, http://micropython.org/
 *
 * The MIT License (MIT)
 *
 * Copyright (c) 2014-2018 Paul Sokolovsky
 * Copyright (c) 2017-2022 Damien P. George
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 * THE SOFTWARE.
 */

#include <errno.h>
#include <stdlib.h>
#include <string.h>
#if MICROPY_VIS_PROFILE
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

#include "py/runtime.h"
#include "py/mphal.h"

#if MICROPY_VIS_PROFILE
#if !defined(_WIN32)
#if defined(__APPLE__)
#include <crt_externs.h>
#else
extern char **environ;
#endif

// Copy while holding the GIL. Never keep libc pointers across Python calls.
static mp_obj_t mp_os_environ_copy(void) {
    mp_obj_t result = mp_obj_new_dict(0);
    #if defined(__APPLE__)
    char **entry = *_NSGetEnviron();
    #else
    char **entry = environ;
    #endif
    for (; entry != NULL && *entry != NULL; ++entry) {
        const char *eq = strchr(*entry, '=');
        if (eq != NULL && eq != *entry) {
            mp_obj_t key = mp_obj_new_str(*entry, eq - *entry);
            mp_obj_dict_store(result, key, mp_obj_new_str_from_cstr(eq + 1));
        }
    }
    return result;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mp_os_environ_copy_obj, mp_os_environ_copy);

static const mp_rom_map_elem_t environ_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__environ) },
    { MP_ROM_QSTR(MP_QSTR_copy), MP_ROM_PTR(&mp_os_environ_copy_obj) },
};
static MP_DEFINE_CONST_DICT(environ_globals, environ_globals_table);

const mp_obj_module_t mp_module_environ = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&environ_globals,
};
MP_REGISTER_MODULE(MP_QSTR__environ, mp_module_environ);
#endif

static const char *env_string(mp_obj_t obj, bool name) {
    if (!mp_obj_is_str(obj)) {
        mp_raise_TypeError(MP_ERROR_TEXT("expected str"));
    }
    size_t len;
    const char *s = mp_obj_str_get_data(obj, &len);
    if (memchr(s, 0, len) != NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("embedded null byte"));
    }
    if (name && (len == 0 || memchr(s, '=', len) != NULL)) {
        mp_raise_ValueError(MP_ERROR_TEXT("illegal environment variable name"));
    }
    return s;
}

static mp_obj_t mp_os_getenv(size_t n_args, const mp_obj_t *args) {
    const char *key = env_string(args[0], false);
    const char *s = strchr(key, '=') == NULL ? getenv(key) : NULL;
#else
static mp_obj_t mp_os_getenv(size_t n_args, const mp_obj_t *args) {
    const char *s = getenv(mp_obj_str_get_str(args[0]));
#endif
    if (s == NULL) {
        if (n_args == 2) {
            return args[1];
        }
        return mp_const_none;
    }
    return mp_obj_new_str_from_cstr(s);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_os_getenv_obj, 1, 2, mp_os_getenv);

static mp_obj_t mp_os_putenv(mp_obj_t key_in, mp_obj_t value_in) {
    #if MICROPY_VIS_PROFILE
    const char *key = env_string(key_in, true);
    const char *value = env_string(value_in, false);
    #else
    const char *key = mp_obj_str_get_str(key_in);
    const char *value = mp_obj_str_get_str(value_in);
    #endif
    int ret;

    #if _WIN32
    ret = _putenv_s(key, value);
    #else
    ret = setenv(key, value, 1);
    #endif

    if (ret == -1) {
        mp_raise_OSError(errno);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_os_putenv_obj, mp_os_putenv);

static mp_obj_t mp_os_unsetenv(mp_obj_t key_in) {
    #if MICROPY_VIS_PROFILE
    const char *key = env_string(key_in, true);
    #else
    const char *key = mp_obj_str_get_str(key_in);
    #endif
    int ret;

    #if _WIN32
    ret = _putenv_s(key, "");
    #else
    ret = unsetenv(key);
    #endif

    if (ret == -1) {
        mp_raise_OSError(errno);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_unsetenv_obj, mp_os_unsetenv);

static mp_obj_t mp_os_system(mp_obj_t cmd_in) {
    const char *cmd = mp_obj_str_get_str(cmd_in);

    MP_THREAD_GIL_EXIT();
    int r = system(cmd);
    MP_THREAD_GIL_ENTER();

    RAISE_ERRNO(r, errno);

    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_system_obj, mp_os_system);

#if MICROPY_VIS_PROFILE
// Process attributes. The Vis process adapter recognises these by identity in
// preexec_fn and asks the jail to apply them; they also work when called.
static mp_obj_t mp_os_umask(mp_obj_t mask_in) {
    return MP_OBJ_NEW_SMALL_INT(umask((mode_t)mp_obj_get_int(mask_in)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_umask_obj, mp_os_umask);

static mp_obj_t mp_os_nice(mp_obj_t inc_in) {
    errno = 0;
    int r = nice(mp_obj_get_int(inc_in));
    if (r == -1 && errno) {
        mp_raise_OSError(errno);
    }
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_nice_obj, mp_os_nice);

static mp_obj_t mp_os_setsid(void) {
    pid_t r = setsid();
    RAISE_ERRNO(r, errno);
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mp_os_setsid_obj, mp_os_setsid);

static mp_obj_t mp_os_setpgrp(void) {
    RAISE_ERRNO(setpgid(0, 0), errno);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mp_os_setpgrp_obj, mp_os_setpgrp);

static mp_obj_t mp_os_pipe(void) {
    int fds[2];
    // CPython creates pipes non-inheritable; exec closes them unless passed.
    RAISE_ERRNO(pipe(fds), errno);
    fcntl(fds[0], F_SETFD, FD_CLOEXEC);
    fcntl(fds[1], F_SETFD, FD_CLOEXEC);
    mp_obj_t items[2] = { MP_OBJ_NEW_SMALL_INT(fds[0]), MP_OBJ_NEW_SMALL_INT(fds[1]) };
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mp_os_pipe_obj, mp_os_pipe);

static mp_obj_t mp_os_write(mp_obj_t fd_in, mp_obj_t data_in) {
    mp_buffer_info_t data;
    mp_get_buffer_raise(data_in, &data, MP_BUFFER_READ);
    ssize_t n;
    MP_HAL_RETRY_SYSCALL(n, write(mp_obj_get_int(fd_in), data.buf, data.len), mp_raise_OSError(err));
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_os_write_obj, mp_os_write);

static mp_obj_t mp_os_read(mp_obj_t fd_in, mp_obj_t size_in) {
    mp_int_t size = mp_obj_get_int(size_in);
    if (size < 0) {
        mp_raise_ValueError(NULL);
    }
    vstr_t vstr;
    vstr_init_len(&vstr, size);
    ssize_t n;
    MP_HAL_RETRY_SYSCALL(n, read(mp_obj_get_int(fd_in), vstr.buf, size), {
        vstr_clear(&vstr);
        mp_raise_OSError(err);
    });
    vstr.len = n;
    return mp_obj_new_bytes_from_vstr(&vstr);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_os_read_obj, mp_os_read);

static mp_obj_t mp_os_close(mp_obj_t fd_in) {
    int r;
    MP_HAL_RETRY_SYSCALL(r, close(mp_obj_get_int(fd_in)), mp_raise_OSError(err));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_close_obj, mp_os_close);
#endif

static mp_obj_t mp_os_errno(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        return MP_OBJ_NEW_SMALL_INT(errno);
    }

    errno = mp_obj_get_int(args[0]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_os_errno_obj, 0, 1, mp_os_errno);
