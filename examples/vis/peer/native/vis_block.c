// Compile a module with Unix REPL await semantics, without executing guest
// code while the compiler flag is set. One peer owns the interpreter.
#include <stdatomic.h>
#include <unistd.h>
#include "py/compile.h"
#include "py/runtime.h"

// Unix can run without the GIL. Count pending starts too, so no worker
// can outlive the peer's last check, even when it spawns another worker.
static atomic_uint workers;

void vis_thread_starting(void) {
    atomic_fetch_add(&workers, 1);
}

void vis_thread_finished(void *ctx) {
    (void)ctx;
    atomic_fetch_sub(&workers, 1);
}

static mp_obj_t block_threads_active(void) {
    return mp_obj_new_bool(atomic_load(&workers) != 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(block_threads_active_obj, block_threads_active);

// Never run guest exit hooks or tear down VM state under a live worker.
static mp_obj_t abort_if_busy(void) {
    if (mp_thread_is_main_thread() && atomic_load(&workers) != 0) {
        _exit(1);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(abort_if_busy_obj, abort_if_busy);

static mp_obj_t block_compile(size_t n_args, const mp_obj_t *args) {
    mp_obj_t source = args[0], scope = args[1];
    mp_map_t *sites = NULL;
    if (n_args == 3 && args[2] != mp_const_none) {
        if (!mp_obj_is_type(args[2], &mp_type_dict)) {
            mp_raise_TypeError(NULL);
        }
        sites = mp_obj_dict_get_map(args[2]);
    }
    if (!mp_obj_is_type(scope, &mp_type_dict)) {
        mp_raise_TypeError(NULL);
    }
    size_t len;
    const char *text = mp_obj_str_get_data(source, &len);
    mp_lexer_t *lex = mp_lexer_new_from_str_len(MP_QSTR__lt_string_gt_, text, len, 0);
    mp_parse_tree_t tree = mp_parse_with_sites(lex, MP_PARSE_FILE_INPUT, sites);
    mp_obj_dict_t *prev = mp_globals_get();
    bool allowed = mp_compile_allow_top_level_await;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_globals_set(MP_OBJ_TO_PTR(scope));
        mp_compile_allow_top_level_await = true;
        mp_obj_t fun = mp_compile(&tree, MP_QSTR__lt_string_gt_, false);
        mp_compile_allow_top_level_await = allowed;
        mp_globals_set(prev);
        nlr_pop();
        return fun;
    }
    mp_compile_allow_top_level_await = allowed;
    mp_globals_set(prev);
    nlr_raise(nlr.ret_val);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(block_compile_obj, 2, 3, block_compile);

// A suspended module restores globals, but STORE_NAME uses thread locals.
static mp_obj_t block_swap_locals(mp_obj_t scope) {
    if (!mp_obj_is_type(scope, &mp_type_dict)) {
        mp_raise_TypeError(NULL);
    }
    mp_obj_dict_t *prev = mp_locals_get();
    mp_locals_set(MP_OBJ_TO_PTR(scope));
    return MP_OBJ_FROM_PTR(prev);
}
static MP_DEFINE_CONST_FUN_OBJ_1(block_swap_locals_obj, block_swap_locals);

static const mp_rom_map_elem_t block_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vis_block) },
    { MP_ROM_QSTR(MP_QSTR_abort_if_busy), MP_ROM_PTR(&abort_if_busy_obj) },
    { MP_ROM_QSTR(MP_QSTR_threads_active), MP_ROM_PTR(&block_threads_active_obj) },
    { MP_ROM_QSTR(MP_QSTR_compile), MP_ROM_PTR(&block_compile_obj) },
    { MP_ROM_QSTR(MP_QSTR_swap_locals), MP_ROM_PTR(&block_swap_locals_obj) },
};
static MP_DEFINE_CONST_DICT(block_globals, block_globals_table);
const mp_obj_module_t vis_block_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&block_globals,
};
MP_REGISTER_MODULE(MP_QSTR__vis_block, vis_block_module);
