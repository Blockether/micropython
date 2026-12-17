#define MICROPY_CONFIG_ROM_LEVEL                (MICROPY_CONFIG_ROM_LEVEL_FULL_FEATURES)
#define MICROPY_GC_SPLIT_HEAP                   (1)
#define MICROPY_GC_SPLIT_HEAP_AUTO              (1)
#define MICROPY_PY_WEAKREF                      (1)

// Enable the Vis language and library behaviour.
#ifndef MICROPY_VIS_PROFILE
#define MICROPY_VIS_PROFILE                     (1)
#endif
#define MICROPY_PY_MARSHAL                      (1)
#define MICROPY_PY_TYPE_ALIASES                 (1)
#define MICROPY_PY_RE_MATCH_GROUPS              (1)
