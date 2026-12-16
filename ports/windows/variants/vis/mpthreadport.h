// Windows Vis thread port. See py/mpthread.h.
#ifndef MICROPY_INCLUDED_WINDOWS_MPTHREADPORT_H
#define MICROPY_INCLUDED_WINDOWS_MPTHREADPORT_H

// No kernel handle: Python locks have no destructor and can be released
// by a different thread. Tickets also keep the GIL from starving waiters.
typedef struct {
    unsigned next;
    unsigned serving;
} mp_thread_mutex_t;

void mp_thread_init(void);
void mp_thread_deinit(void);
void mp_thread_gc_others(void);

// Atomic-section hooks shared with ports/unix/mphalport.h.
void mp_thread_unix_begin_atomic_section(void);
void mp_thread_unix_end_atomic_section(void);

#endif
