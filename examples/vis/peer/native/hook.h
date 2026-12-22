// Only the session build polls the wire. Other Unix builds have no VM hook.
void vis_check_control(void);
#define MICROPY_VM_HOOK_LOOP vis_check_control();
#define MICROPY_VIS_METHOD_SITES (1)

void vis_thread_starting(void);
void vis_thread_finished(void *ctx);
#define MICROPY_THREAD_STARTING vis_thread_starting
#define MICROPY_THREAD_FINISHED vis_thread_finished
