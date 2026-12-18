#include "lz_vms.h"

#include <inttypes.h>
#include <stdio.h>

int main(void)
{
    struct bvm_vm *vm = LZ_VM_GET(counter);
    uint32_t result = 0u;
    if (bvm_init(vm).status != BVM_OK ||
        bvm_vm_push_u32(vm, 41u) != BVM_OK ||
        bvm_vm_run(vm, BVM_CALL_THREAD) != BVM_OK ||
        bvm_vm_pop_u32(vm, &result) != BVM_OK || result != 42u ||
        bvm_vm_push_u32(vm, UINT32_MAX) != BVM_OK ||
        bvm_vm_run(vm, BVM_CALL_THREAD) != BVM_ERR_NATIVE_FAULT ||
        bvm_vm_deinit(vm) != BVM_OK) {
        return 1;
    }
    printf("%" PRIu32 "\n", result);
    return 0;
}
