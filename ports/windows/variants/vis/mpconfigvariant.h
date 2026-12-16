// Match the session modules and compiler used by the Unix peer.
#define MICROPY_CONFIG_ROM_LEVEL (MICROPY_CONFIG_ROM_LEVEL_EXTRA_FEATURES)
#define MICROPY_COMP_ALLOW_TOP_LEVEL_AWAIT (1)
#define MICROPY_PY_TYPE_ALIASES (1)
#define MICROPY_PY_RE_MATCH_GROUPS (1)
#define MICROPY_PY_WEAKREF (1)
#define MICROPY_PYEXEC_ASYNCIO (1)

// Windows has no mpthreadport or GC scan for other workers' stacks.
#define MICROPY_PY_THREAD (0)

#if defined(__aarch64__)
// Windows long is too small to save ARM64 pointers in the generic GC helper.
#define MICROPY_GCREGS_SETJMP (1)
// Use the portable half decoder: Clang diagnoses the implicit _Float16 promotion.
#define MICROPY_FLOAT_USE_NATIVE_FLT16 (0)
#endif
