// Match the session modules and compiler used by the Unix peer.
#ifndef MICROPY_VIS_PROFILE
#define MICROPY_VIS_PROFILE (1)
#endif
#define MICROPY_CONFIG_ROM_LEVEL (MICROPY_CONFIG_ROM_LEVEL_EXTRA_FEATURES)
#define MICROPY_COMP_ALLOW_TOP_LEVEL_AWAIT (1)
#define MICROPY_PY_TYPE_ALIASES (1)
#define MICROPY_PY_RE_MATCH_GROUPS (1)
#define MICROPY_PY_WEAKREF (1)
#define MICROPY_PYEXEC_ASYNCIO (1)

#define MICROPY_PY_THREAD (1)
#define MICROPY_PY_THREAD_GIL (1)
// Use native stacks, not modthread's 128-slot experimental Python stack.
#define MICROPY_ENABLE_PYSTACK (0)
// Save all nonvolatile registers for the Windows calling convention.
#define MICROPY_GCREGS_SETJMP (1)

#if defined(__aarch64__)
// Use the portable half decoder: Clang diagnoses the implicit _Float16 promotion.
#define MICROPY_FLOAT_USE_NATIVE_FLT16 (0)
#endif
