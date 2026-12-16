// Only the session build polls the wire. Other Unix builds have no VM hook.
void vis_check_control(void);
#define MICROPY_VM_HOOK_LOOP vis_check_control();
