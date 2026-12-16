// Native Windows workers for the Vis variant. The GIL protects the list,
// including publication of each worker's stack and removal before return.
#include <errno.h>
#include <limits.h>
#include <process.h>
#include <stdlib.h>
#include <windows.h>
#include "py/gc.h"
#include "py/runtime.h"

#if !MICROPY_PY_THREAD_GIL || MICROPY_ENABLE_PYSTACK
#error Windows workers require the GIL and native stacks
#endif

typedef struct _worker_t {
    struct _worker_t *next;
    HANDLE handle;
    void *(*entry)(void *);
    void *arg;
    char *stack_top;
} worker_t;

static worker_t main_worker;
static worker_t *workers;
static _Thread_local worker_t *current;
static _Thread_local mp_state_thread_t *state;
static CRITICAL_SECTION atomic_section;
static SRWLOCK mutex_guard = SRWLOCK_INIT;
static CONDITION_VARIABLE mutex_changed = CONDITION_VARIABLE_INIT;

void mp_thread_init(void) {
    HANDLE process = GetCurrentProcess();
    if (!DuplicateHandle(process, GetCurrentThread(), process, &main_worker.handle,
        THREAD_GET_CONTEXT | THREAD_SUSPEND_RESUME, FALSE, 0)) {
        _exit(1);
    }
    InitializeCriticalSection(&atomic_section);
    workers = current = &main_worker;
    state = &mp_state_ctx.thread;
}

void mp_thread_deinit(void) {
    // Called with the GIL just before process exit. Never free the VM heap
    // under a pending or blocked worker, or wait forever for a daemon.
    if (workers != &main_worker) {
        _exit(1);
    }
    CloseHandle(main_worker.handle);
    // The console control handler can still use atomic_section until exit.
}

mp_state_thread_t *mp_thread_get_state(void) {
    return state;
}

void mp_thread_set_state(mp_state_thread_t *ts) {
    state = ts;
}

mp_uint_t mp_thread_get_id(void) {
    return GetCurrentThreadId();
}

static unsigned __stdcall worker_entry(void *arg) {
    current = arg;
    current->entry(current->arg);
    return 0;
}

mp_uint_t mp_thread_create(void *(*entry)(void *), void *arg, size_t *stack_size) {
    // _beginthreadex takes an unsigned reservation. Leave space for the
    // CRT, guard pages and native frames below the VM stack limit.
    const unsigned margin = 64 * 1024;
    if (*stack_size > UINT_MAX - margin) {
        mp_raise_OSError(EINVAL);
    }
    if (*stack_size < margin) {
        *stack_size = margin;
    }
    worker_t *worker = calloc(1, sizeof(*worker));
    if (!worker) {
        mp_raise_OSError(ENOMEM);
    }
    worker->entry = entry;
    worker->arg = arg;
    unsigned id;
    worker->handle = (HANDLE)_beginthreadex(NULL, *stack_size + margin, worker_entry,
        worker, STACK_SIZE_PARAM_IS_A_RESERVATION, &id);
    if (!worker->handle) {
        int err = errno;
        free(worker);
        mp_raise_OSError(err);
    }
    worker->next = workers;
    workers = worker;
    return id;
}

void mp_thread_start(void) {
    current->stack_top = state->stack_top;
}

void mp_thread_finish(void) {
    worker_t **link = &workers;
    while (*link != current) {
        link = &(*link)->next;
    }
    *link = current->next;
    CloseHandle(current->handle);
    free(current);
    current = NULL;
}

static void collect_stack(HANDLE handle, uintptr_t top) {
    CONTEXT context = { 0 };
    context.ContextFlags = CONTEXT_FULL;
    if (SuspendThread(handle) == (DWORD)-1) {
        _exit(1);
    }
    // GetThreadContext completes the suspension. Do not allocate, log or
    // acquire locks until resume: the target might own a CRT lock.
    BOOL captured = GetThreadContext(handle, &context);
    #if defined(__aarch64__)
    uintptr_t sp = context.Sp;
    #elif defined(__x86_64__)
    uintptr_t sp = context.Rsp;
    #elif defined(__i386__)
    uintptr_t sp = context.Esp;
    #else
    #error Unsupported Windows stack pointer
    #endif
    if (captured && sp && sp <= top) {
        gc_collect_root((void **)(void *)&context, sizeof(context) / sizeof(uintptr_t));
        gc_collect_root((void **)sp, (top - sp) / sizeof(uintptr_t));
    }
    // Never sweep if even one live stack could not be scanned.
    if (ResumeThread(handle) == (DWORD)-1 || !captured || !sp || sp > top) {
        _exit(1);
    }
}

void mp_thread_gc_others(void) {
    for (worker_t *worker = workers; worker; worker = worker->next) {
        // Root the entry record even before the worker takes the GIL.
        gc_collect_root(&worker->arg, 1);
        if (worker != current) {
            char *top = worker == &main_worker ? MP_STATE_MAIN_THREAD(stack_top) : worker->stack_top;
            if (top) {
                collect_stack(worker->handle, (uintptr_t)top);
            }
        }
    }
}

void mp_thread_unix_begin_atomic_section(void) {
    EnterCriticalSection(&atomic_section);
}

void mp_thread_unix_end_atomic_section(void) {
    LeaveCriticalSection(&atomic_section);
}

void mp_thread_mutex_init(mp_thread_mutex_t *mutex) {
    mutex->next = mutex->serving = 0;
}

int mp_thread_mutex_lock(mp_thread_mutex_t *mutex, int wait) {
    AcquireSRWLockExclusive(&mutex_guard);
    if (!wait && mutex->next != mutex->serving) {
        ReleaseSRWLockExclusive(&mutex_guard);
        return 0;
    }
    unsigned ticket = mutex->next++;
    while (ticket != mutex->serving) {
        if (!SleepConditionVariableSRW(&mutex_changed, &mutex_guard, INFINITE, 0)) {
            _exit(1);
        }
    }
    ReleaseSRWLockExclusive(&mutex_guard);
    return 1;
}

void mp_thread_mutex_unlock(mp_thread_mutex_t *mutex) {
    AcquireSRWLockExclusive(&mutex_guard);
    if (++mutex->serving != mutex->next) {
        WakeAllConditionVariable(&mutex_changed);
    }
    ReleaseSRWLockExclusive(&mutex_guard);
}
