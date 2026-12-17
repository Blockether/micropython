// Read the same bytecode prelude as mp_setup_code_state, without exposing pointers.
#include "py/runtime.h"
#include "py/bc.h"
#include "py/objfun.h"
#include "py/objtuple.h"

#if MICROPY_VIS_PROFILE

extern const mp_obj_type_t mp_type_closure;

// Prefixes of the private wrappers in objboundmeth.c and objclosure.c.
typedef struct {
    mp_obj_base_t base;
    mp_obj_t fun;
    size_t n_closed;
} inspect_closure_t;

typedef struct {
    mp_obj_base_t base;
    mp_obj_t meth;
} inspect_method_t;

static mp_obj_t inspect_unwrap(mp_obj_t obj, size_t *closed) {
    if (mp_obj_is_type(obj, &mp_type_bound_meth)) {
        obj = ((inspect_method_t *)MP_OBJ_TO_PTR(obj))->meth;
    }
    if (mp_obj_is_type(obj, &mp_type_closure)) {
        const inspect_closure_t *closure = MP_OBJ_TO_PTR(obj);
        obj = closure->fun;
        *closed = closure->n_closed;
    }
    return obj;
}

static mp_obj_t inspect_generator(mp_obj_t obj) {
    size_t closed;
    obj = inspect_unwrap(obj, &closed);
    return mp_obj_new_bool(mp_obj_is_type(obj, &mp_type_gen_wrap));
}
static MP_DEFINE_CONST_FUN_OBJ_1(inspect_generator_obj, inspect_generator);

static mp_obj_t inspect_params(mp_obj_t obj) {
    bool bound = mp_obj_is_type(obj, &mp_type_bound_meth);
    size_t closed = 0;
    obj = inspect_unwrap(obj, &closed);
    if (!mp_obj_is_type(obj, &mp_type_fun_bc) && !mp_obj_is_type(obj, &mp_type_gen_wrap)) {
        mp_raise_ValueError(MP_ERROR_TEXT("no bytecode signature"));
    }
    const mp_obj_fun_bc_t *fun = MP_OBJ_TO_PTR(obj);
    const byte *ip = fun->bytecode;
    size_t state, exc, flags, pos, kw, defaults;
    MP_BC_PRELUDE_SIG_DECODE_INTO(ip, state, exc, flags, pos, kw, defaults);
    (void)state;
    (void)exc;
    MP_BC_PRELUDE_SIZE_DECODE(ip);
    ip = mp_decode_uint_skip(ip); // function name
    size_t skip = closed + bound;
    if (skip > pos) {
        if (!(flags & MP_SCOPE_FLAG_VARARGS)) {
            mp_raise_ValueError(MP_ERROR_TEXT("invalid method signature"));
        }
        skip = pos;
    }
    mp_obj_tuple_t *names = MP_OBJ_TO_PTR(mp_obj_new_tuple(pos + kw - skip, NULL));
    for (size_t i = 0; i < pos + kw; i++) {
        qstr name = mp_decode_uint(&ip);
        #if MICROPY_EMIT_BYTECODE_USES_QSTR_TABLE
        name = fun->context->constants.qstr_table[name];
        #endif
        if (i >= skip) {
            names->items[i - skip] = name == MP_QSTRnull ? mp_const_none : MP_OBJ_NEW_QSTR(name);
        }
    }
    size_t count = MIN(defaults, pos - skip);
    mp_obj_t result[] = {
        MP_OBJ_FROM_PTR(names), MP_OBJ_NEW_SMALL_INT(pos - skip),
        mp_obj_new_tuple(count, fun->extra_args + defaults - count),
        flags & MP_SCOPE_FLAG_DEFKWARGS ? fun->extra_args[defaults] : mp_const_none,
        mp_obj_new_bool(flags & MP_SCOPE_FLAG_VARARGS), mp_obj_new_bool(flags & MP_SCOPE_FLAG_VARKEYWORDS),
    };
    return mp_obj_new_tuple(MP_ARRAY_SIZE(result), result);
}
static MP_DEFINE_CONST_FUN_OBJ_1(inspect_params_obj, inspect_params);

static const mp_rom_map_elem_t inspect_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__inspect) },
    { MP_ROM_QSTR(MP_QSTR_generator), MP_ROM_PTR(&inspect_generator_obj) },
    { MP_ROM_QSTR(MP_QSTR_params), MP_ROM_PTR(&inspect_params_obj) },
};
static MP_DEFINE_CONST_DICT(inspect_globals, inspect_globals_table);

const mp_obj_module_t mp_module_inspect = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&inspect_globals,
};
MP_REGISTER_MODULE(MP_QSTR__inspect, mp_module_inspect);

#endif // MICROPY_VIS_PROFILE
