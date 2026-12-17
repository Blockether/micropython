/*
 * This file is part of the MicroPython project, http://micropython.org/
 * The MIT License (MIT)
 */

// Included by extmod/modos.c. Neither Emscripten's libc defaults nor the
// Node process environment are part of the interpreter's environment.
#include <string.h>

MP_REGISTER_ROOT_POINTER(mp_obj_t wasm_environ);

static mp_obj_t wasm_environ_dict(void) {
    if (MP_STATE_PORT(wasm_environ) == MP_OBJ_NULL) {
        MP_STATE_PORT(wasm_environ) = mp_obj_new_dict(0);
    }
    return MP_STATE_PORT(wasm_environ);
}

static void check_env_string(mp_obj_t obj, bool name) {
    if (!mp_obj_is_str(obj)) {
        mp_raise_TypeError(MP_ERROR_TEXT("expected str"));
    }
    size_t len;
    const char *s = mp_obj_str_get_data(obj, &len);
    if (memchr(s, 0, len)) {
        mp_raise_ValueError(MP_ERROR_TEXT("embedded null byte"));
    }
    if (name && (len == 0 || memchr(s, '=', len))) {
        mp_raise_ValueError(MP_ERROR_TEXT("illegal environment variable name"));
    }
}

static mp_obj_t mp_os_getenv(size_t n_args, const mp_obj_t *args) {
    check_env_string(args[0], false);
    mp_map_elem_t *elem = mp_map_lookup(mp_obj_dict_get_map(wasm_environ_dict()), args[0], MP_MAP_LOOKUP);
    if (elem != NULL) {
        return elem->value;
    }
    return n_args == 2 ? args[1] : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_os_getenv_obj, 1, 2, mp_os_getenv);

static mp_obj_t mp_os_putenv(mp_obj_t key, mp_obj_t value) {
    check_env_string(key, true);
    check_env_string(value, false);
    mp_obj_dict_store(wasm_environ_dict(), key, value);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_os_putenv_obj, mp_os_putenv);

static mp_obj_t mp_os_unsetenv(mp_obj_t key) {
    check_env_string(key, true);
    mp_map_lookup(mp_obj_dict_get_map(wasm_environ_dict()), key, MP_MAP_LOOKUP_REMOVE_IF_FOUND);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_os_unsetenv_obj, mp_os_unsetenv);

static mp_obj_t mp_os_environ_copy(void) {
    return mp_obj_dict_copy(wasm_environ_dict());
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
