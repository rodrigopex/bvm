#include <stdio.h>
#include <string.h>
#include "api.h"
#include "lz_vms.h"

#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "check failed at line %d: %s\n", __LINE__, #x); return 1; \
} } while (0)

/* One immutable buffer/loan shared by both independently generated VMs. */
static const uint8_t portable[] = {
#include "stateful/package.inc"
};
static const uint8_t larger[] = {
#include "larger/package.inc"
};
#include "negative.inc"

static unsigned calls;
static unsigned observations;
static uint32_t last_input;
static uint32_t arguments[128];
uint32_t machine_step(void *user, uint32_t value)
{
    if (user != NULL) { return 0; }
    if (calls >= sizeof(arguments) / sizeof(arguments[0])) { return 0; }
    arguments[calls++] = value;
    last_input = value;
    return value + UINT32_C(1);
}

uint32_t machine_observe(void *user, uint32_t value)
{
    if (user != NULL) { return 0; }
    ++observations;
    last_input = value;
    return value;
}

static int run(struct bvm_vm *vm, uint32_t input, uint32_t expected)
{
    uint32_t output = 0;
    CHECK(bvm_vm_push_u32(vm, input) == BVM_OK);
    CHECK(bvm_vm_run(vm, BVM_CALL_THREAD) == BVM_OK);
    CHECK(bvm_vm_pop_u32(vm, &output) == BVM_OK);
    CHECK(output == expected);
    return 0;
}

static int run_stateful(struct bvm_vm *vm, uint32_t input, uint32_t expected)
{
    const unsigned before = calls;
    const unsigned observed_before = observations;
    CHECK(run(vm, input, expected) == 0);
    CHECK(calls == before + 2u && observations == observed_before);
    CHECK(arguments[before] == input);
    CHECK(arguments[before + 1u] == expected - UINT32_C(1));
    return 0;
}

/* Pin the embedded include to the actual standalone CLI artifact. */
static int same_file(const char *path, const uint8_t *bytes, size_t size)
{
    FILE *file = fopen(path, "rb");
    CHECK(file != NULL);
    for (size_t i = 0; i < size; ++i) {
        CHECK(fgetc(file) == (int)bytes[i]);
    }
    CHECK(fgetc(file) == EOF);
    CHECK(ferror(file) == 0);
    CHECK(fclose(file) == 0);
    return 0;
}

int main(int argc, char **argv)
{
    const struct bvm_behavior_image next = {portable, sizeof(portable)};
    const struct bvm_behavior_image big = {larger, sizeof(larger)};
    const struct bvm_behavior_image positive = {allowed_native, sizeof(allowed_native)};
    struct bvm_vm *small = LZ_VM_GET(demo);
    struct bvm_vm *large = LZ_VM_GET(empty);
    struct bvm_vm *preloaded = LZ_VM_GET(demo_init);
    struct bvm_vm *sealed = LZ_VM_GET(sealed);
    CHECK(argc == 3);
    CHECK(same_file(argv[1], portable, sizeof(portable)) == 0);
    CHECK(same_file(argv[2], larger, sizeof(larger)) == 0);
    /* Test-only provisioning inspection: preload and standalone bytes agree. */
    CHECK(preloaded->private_provision->initial->size == sizeof(portable));
    CHECK(memcmp(preloaded->private_provision->initial->bytes,
                 portable, sizeof(portable)) == 0);
    CHECK(sealed->private_provision->initial->size == sizeof(portable));
    CHECK(memcmp(sealed->private_provision->initial->bytes,
                 portable, sizeof(portable)) == 0);
    CHECK(bvm_init(small).status == BVM_OK);
    CHECK(bvm_init(large).status == BVM_OK);
    CHECK(bvm_init(preloaded).status == BVM_OK);
    CHECK(bvm_init(sealed).status == BVM_OK);
    CHECK(calls == 0u && observations == 0u); /* Admission executes no natives. */
    CHECK(bvm_vm_run(small, BVM_CALL_THREAD) == BVM_ERR_NO_PROGRAM);
    CHECK(bvm_vm_run(large, BVM_CALL_THREAD) == BVM_ERR_NO_PROGRAM);
    CHECK(bvm_vm_load(small, &next).status == BVM_OK);
    CHECK(bvm_vm_load(large, &next).status == BVM_OK);
    CHECK(run_stateful(small, 40, 101) == 0);
    CHECK(calls == 2u && last_input == 100u);
    CHECK(arguments[0] == 40u && arguments[1] == 100u);
    CHECK(run_stateful(small, 50, 102) == 0);
    CHECK(calls == 4u && last_input == 101u);
    CHECK(run_stateful(large, 60, 101) == 0); /* No state shared with small. */
    CHECK(calls == 6u && last_input == 100u);
    CHECK(run_stateful(small, 70, 103) == 0);
    CHECK(calls == 8u && last_input == 102u);
    CHECK(run_stateful(large, 80, 102) == 0);
    CHECK(calls == 10u && observations == 0u);
    CHECK(run_stateful(preloaded, 90, 101) == 0);
    CHECK(run_stateful(sealed, 90, 101) == 0);
    /* This replacement fits both inferred preloads; only sealing rejects it. */
    CHECK(bvm_vm_load(preloaded, &positive).status == BVM_OK);
    CHECK(run(preloaded, 40, 41) == 0);
    CHECK(bvm_vm_load(sealed, &positive).status == BVM_ERR_SEALED);
    CHECK(run_stateful(sealed, 90, 102) == 0);

    /* Same trait exposes unused natives too: larger imports math.observe.
     * This package's only failing dimension on small is data capacity. */
    CHECK(bvm_vm_load(large, &big).status == BVM_OK);
    CHECK(run(large, 1234, 1234) == 0);
    CHECK(observations == 1u && last_input == 1234u);
    CHECK(bvm_vm_push_u32(small, 71) == BVM_OK);
    unsigned before = calls;
    struct bvm_vm_load_result result = bvm_vm_load(small, &big);
    CHECK(result.status == BVM_ERR_ADMISSION);
    CHECK(result.admission == BVM_PACKAGE_DATA_CAPACITY);
    CHECK(calls == before && observations == 1u);
    CHECK(bvm_vm_run(small, BVM_CALL_THREAD) == BVM_OK);
    uint32_t value = 0;
    CHECK(bvm_vm_pop_u32(small, &value) == BVM_OK);
    CHECK(value == 104u); /* Prior state AND staged input survived. */
    CHECK(calls == before + 2u);
    CHECK(arguments[before] == 71u && arguments[before + 1u] == 103u);
    /* Separate scenario: unread result, no staged input. */
    CHECK(bvm_vm_push_u32(small, 72) == BVM_OK);
    CHECK(bvm_vm_run(small, BVM_CALL_THREAD) == BVM_OK);
    CHECK(arguments[calls - 2u] == 72u && arguments[calls - 1u] == 104u);
    before = calls;
    result = bvm_vm_load(small, &big);
    CHECK(result.status == BVM_ERR_ADMISSION);
    CHECK(result.admission == BVM_PACKAGE_DATA_CAPACITY);
    CHECK(calls == before && observations == 1u);
    CHECK(bvm_vm_pop_u32(small, &value) == BVM_OK && value == 105u);
    CHECK(run_stateful(small, 73, 106) == 0);

    /* Hand-assembled independent negatives, not mutated compiler output. */
    const struct {
        const uint8_t *bytes;
        size_t size;
        enum bvm_package_admission reason;
    } rejects[] = {
        {malformed, sizeof(malformed), BVM_PACKAGE_FORMAT},
        {wrong_interface, sizeof(wrong_interface), BVM_PACKAGE_INTERFACE},
        {wrong_return, sizeof(wrong_return), BVM_PACKAGE_INTERFACE},
        {missing_native, sizeof(missing_native), BVM_PACKAGE_INTERFACE},
        {mismatched_native, sizeof(mismatched_native), BVM_PACKAGE_INTERFACE},
        {too_much_data, sizeof(too_much_data), BVM_PACKAGE_DATA_CAPACITY}
    };
    uint32_t expected = 106;
    for (size_t i = 0; i < sizeof(rejects) / sizeof(rejects[0]); ++i) {
        const struct bvm_behavior_image bad = {rejects[i].bytes, rejects[i].size};
        CHECK(bvm_vm_push_u32(small, 20) == BVM_OK);
        before = calls;
        result = bvm_vm_load(small, &bad);
        CHECK(result.status == BVM_ERR_ADMISSION);
        CHECK(result.admission == rejects[i].reason);
        CHECK(calls == before && observations == 1u);
        CHECK(bvm_vm_run(small, BVM_CALL_THREAD) == BVM_OK);
        ++expected;
        CHECK(bvm_vm_pop_u32(small, &value) == BVM_OK && value == expected);
        CHECK(calls == before + 2u && observations == 1u);
        CHECK(arguments[before] == 20u && arguments[before + 1u] == expected - 1u);
    }
    CHECK(bvm_vm_load(large, &positive).status == BVM_OK);
    CHECK(run(large, 40, 41) == 0);
    CHECK(run_stateful(small, 74, expected + 1u) == 0); /* Other load did not reset it. */
    CHECK(bvm_vm_deinit(small) == BVM_OK);
    CHECK(bvm_vm_deinit(large) == BVM_OK);
    CHECK(bvm_vm_deinit(sealed) == BVM_OK);
    CHECK(bvm_vm_deinit(preloaded) == BVM_OK);
    return 0;
}
