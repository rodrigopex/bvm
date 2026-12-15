#include "sampling.h"
#include "bvm_package_internal.h"

enum bvm_status sampling_invoke(struct bvm_package_instance *instance, uint32_t id,
                                int32_t *application_status)
{
    if (application_status == NULL) {
        return BVM_ERR_ARGUMENT;
    }
    const enum bvm_status status = bvm_exec_entry(
        instance, id == 0u ? NULL : &id, BVM_CALL_THREAD, NULL, 0u);
    if (status != BVM_OK) {
        return status;
    }
    const struct bvm_package_results result = bvm_package_results(instance);
    if (result.count != 1u) {
        return BVM_ERR_NATIVE_EFFECT;
    }
    *application_status = bvm_cell_as_i32(result.cells[0]);
    return BVM_OK;
}
