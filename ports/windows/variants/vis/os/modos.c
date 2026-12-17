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

#include "py/runtime.h"
#include "py/mphal.h"

#include <windows.h>
#include <wchar.h>

#include "py/nlr.h"

// Read and write the inherited process environment, not the CRT's private
// narrow copy. In particular, SetEnvironmentVariableW distinguishes "" from NULL.
static wchar_t *env_wide(mp_obj_t obj, bool name) {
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
    int size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, NULL, 0);
    if (size == 0 || size > 32767) {
        mp_raise_ValueError(MP_ERROR_TEXT("invalid environment string"));
    }
    wchar_t *wide = m_new(wchar_t, size);
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, wide, size)) {
        mp_raise_OSError(GetLastError());
    }
    return wide;
}

static mp_obj_t env_string(const wchar_t *s, int len) {
    if (len == 0) {
        return MP_OBJ_NEW_QSTR(MP_QSTR_);
    }
    int size = WideCharToMultiByte(CP_UTF8, 0, s, len, NULL, 0, NULL, NULL);
    if (!size) {
        mp_raise_OSError(GetLastError());
    }
    vstr_t utf8;
    vstr_init_len(&utf8, size);
    if (!WideCharToMultiByte(CP_UTF8, 0, s, len, utf8.buf, size, NULL, NULL)) {
        mp_raise_OSError(GetLastError());
    }
    return mp_obj_new_str_from_vstr(&utf8);
}

static mp_obj_t mp_os_getenv(size_t n_args, const mp_obj_t *args) {
    wchar_t *name = env_wide(args[0], true);
    wchar_t local[128];
    wchar_t *buf = local;
    DWORD size = MP_ARRAY_SIZE(local);
    for (;;) {
        SetLastError(ERROR_SUCCESS);
        DWORD len = GetEnvironmentVariableW(name, buf, size);
        if (len == 0) {
            DWORD error = GetLastError();
            if (error == ERROR_ENVVAR_NOT_FOUND) {
                return n_args == 2 ? args[1] : mp_const_none;
            }
            if (error != ERROR_SUCCESS) {
                mp_raise_OSError(error);
            }
        }
        if (len < size) {
            return env_string(buf, len);
        }
        // On insufficient space the returned size includes the terminator.
        size = len;
        buf = m_new(wchar_t, size);
    }
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_os_getenv_obj, 1, 2, mp_os_getenv);

static mp_obj_t mp_os_putenv(mp_obj_t key_in, mp_obj_t value_in) {
    wchar_t *key = env_wide(key_in, true);
    wchar_t *value = env_wide(value_in, false);
    if (!SetEnvironmentVariableW(key, value)) {
        mp_raise_OSError(GetLastError());
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_os_putenv_obj, mp_os_putenv);

static mp_obj_t mp_os_unsetenv(mp_obj_t key_in) {
    wchar_t *key = env_wide(key_in, true);
    if (!SetEnvironmentVariableW(key, NULL)) {
        DWORD error = GetLastError();
        if (error != ERROR_ENVVAR_NOT_FOUND) {
            mp_raise_OSError(error);
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_unsetenv_obj, mp_os_unsetenv);

typedef struct {
    nlr_jump_callback_node_t callback;
    wchar_t *block;
} env_snapshot_t;

static void env_snapshot_free(void *ctx) {
    env_snapshot_t *snapshot = ctx;
    FreeEnvironmentStringsW(snapshot->block);
}

static mp_obj_t mp_os_environ_copy(void) {
    mp_obj_t result = mp_obj_new_dict(0);
    env_snapshot_t snapshot;
    snapshot.block = GetEnvironmentStringsW();
    if (snapshot.block == NULL) {
        mp_raise_OSError(GetLastError());
    }
    nlr_push_jump_callback(&snapshot.callback, env_snapshot_free);
    for (const wchar_t *s = snapshot.block; *s; s += wcslen(s) + 1) {
        const wchar_t *eq = wcschr(s, L'=');
        // Skip Windows' hidden per-drive working directories (=C:=...).
        if (eq == NULL || eq == s) {
            continue;
        }
        int len = eq - s;
        int size = LCMapStringW(LOCALE_INVARIANT, LCMAP_UPPERCASE, s, len, NULL, 0);
        if (!size) {
            mp_raise_OSError(GetLastError());
        }
        wchar_t *upper = m_new(wchar_t, size);
        if (!LCMapStringW(LOCALE_INVARIANT, LCMAP_UPPERCASE, s, len, upper, size)) {
            mp_raise_OSError(GetLastError());
        }
        mp_obj_t key = env_string(upper, size);
        mp_obj_dict_store(result, key, env_string(eq + 1, wcslen(eq + 1)));
    }
    nlr_pop_jump_callback(true);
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

static mp_obj_t mp_os_system(mp_obj_t cmd_in) {
    const char *cmd = mp_obj_str_get_str(cmd_in);

    MP_THREAD_GIL_EXIT();
    int r = system(cmd);
    MP_THREAD_GIL_ENTER();

    RAISE_ERRNO(r, errno);

    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_system_obj, mp_os_system);

static mp_obj_t mp_os_errno(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        return MP_OBJ_NEW_SMALL_INT(errno);
    }

    errno = mp_obj_get_int(args[0]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_os_errno_obj, 0, 1, mp_os_errno);
