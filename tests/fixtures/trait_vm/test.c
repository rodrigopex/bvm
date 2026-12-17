#include <stdio.h>
#include "api.h"
#include "lz_vms.h"

#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "check failed at line %d: %s\n", __LINE__, #x); return 1; \
} } while (0)

static const uint8_t package[] = {
#include "standalone/package.inc"
};
static unsigned calls;

uint32_t counter_step(void *user, uint32_t value)
{
    if (user != NULL) { return 0; }
    ++calls;
    return value + UINT32_C(1);
}

int counter_frame(struct bvm_native_stack *stack, void *user)
{
    uint32_t value;
    if (user != NULL || !bvm_native_pop(stack, &value)) { return -1; }
    ++calls;
    return bvm_native_push(stack, value) ? 1 : -1;
}

static int run(struct bvm_vm *vm)
{
    uint32_t value = 0;
    CHECK(bvm_vm_push_u32(vm, 40) == BVM_OK);
    CHECK(bvm_vm_run(vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(bvm_vm_pop_u32(vm, &value) == BVM_OK);
    CHECK(value == 41);
    return 0;
}

int main(void)
{
    const struct bvm_behavior_image image = {package, sizeof(package)};
    struct bvm_vm *empty = LZ_VM_GET(trait_empty);
    struct bvm_vm *preloaded = LZ_VM_GET(trait_preloaded);
    struct bvm_vm *sealed = LZ_VM_GET(trait_sealed);
    struct bvm_vm *bad = LZ_VM_GET(trait_bad);
    struct bvm_vm copy = *preloaded;
    CHECK(bvm_init(NULL).status == BVM_ERR_ARGUMENT);
    CHECK(bvm_init(&copy).status == BVM_ERR_ARGUMENT);
    CHECK(bvm_init(empty).status == BVM_OK);
    CHECK(bvm_vm_run(empty, BVM_CALL_THREAD) == BVM_ERR_NO_PROGRAM);
    CHECK(bvm_init(preloaded).status == BVM_OK);
    CHECK(bvm_init(sealed).status == BVM_OK);
    CHECK(bvm_init(preloaded).status == BVM_ERR_ARGUMENT);
    const struct bvm_vm_load_result rejected = bvm_init(bad);
    CHECK(rejected.status == BVM_ERR_ADMISSION);
    CHECK(rejected.admission == BVM_PACKAGE_FORMAT);
    CHECK(bvm_vm_run(bad, BVM_CALL_THREAD) == BVM_ERR_NO_PROGRAM);
    CHECK(calls == 0u); /* Independent admission executes no natives. */
    CHECK(run(preloaded) == 0);
    CHECK(run(sealed) == 0);
    CHECK(bvm_vm_load(empty, &image).status == BVM_OK);
    CHECK(run(empty) == 0);
    CHECK(bvm_vm_load(preloaded, &image).status == BVM_OK);
    CHECK(run(preloaded) == 0);
    CHECK(bvm_vm_load(sealed, &image).status == BVM_ERR_SEALED);
    CHECK(calls == 8u);
    CHECK(bvm_vm_deinit(empty) == BVM_OK);
    CHECK(bvm_vm_deinit(preloaded) == BVM_OK);
    CHECK(bvm_vm_deinit(sealed) == BVM_OK);
    CHECK(bvm_vm_deinit(bad) == BVM_OK);
    CHECK(bvm_vm_deinit(preloaded) == BVM_ERR_ARGUMENT);
    CHECK(bvm_init(empty).status == BVM_OK);
    CHECK(bvm_vm_run(empty, BVM_CALL_THREAD) == BVM_ERR_NO_PROGRAM);
    CHECK(bvm_init(preloaded).status == BVM_OK);
    CHECK(run(preloaded) == 0);
    CHECK(bvm_init(sealed).status == BVM_OK);
    CHECK(run(sealed) == 0);
    CHECK(bvm_init(bad).admission == BVM_PACKAGE_FORMAT);
    CHECK(bvm_vm_deinit(empty) == BVM_OK);
    CHECK(bvm_vm_deinit(preloaded) == BVM_OK);
    CHECK(bvm_vm_deinit(sealed) == BVM_OK);
    CHECK(bvm_vm_deinit(bad) == BVM_OK);
    return 0;
}
