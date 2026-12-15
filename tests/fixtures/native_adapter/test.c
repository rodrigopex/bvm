#include "bvm_manifest.h"
#include "api.h"
#include "bvm_package_internal.h"

#include <stdio.h>

enum { PACKAGE_CAPACITY = 512, STACK_CAPACITY = 8, DATA_CAPACITY = 8,
       NATIVE_COUNT = BVM_MANIFEST_NATIVE_COUNT, SCRATCH_CAPACITY = 2048 };

static int fail(const char *condition, int line)
{
    (void)fprintf(stderr, "%s:%d: %s\n", __FILE__, line, condition);
    return 1;
}

#define CHECK(condition) do { if (!(condition)) return fail(#condition, __LINE__); } while (0)

static const uint8_t package[] = {
#include "package.inc"
};

int main(void)
{
    uint32_t stack[STACK_CAPACITY];
    uint32_t data[DATA_CAPACITY];
    uint8_t scratch[SCRATCH_CAPACITY];
    struct bvm_native_authority natives[NATIVE_COUNT];
    const struct bvm_native_authority *bindings[NATIVE_COUNT];
    void *users[NATIVE_COUNT];
    struct adapter_observation observation = {0};
    struct bvm_verified_package view = {0};
    struct bvm_package_instance instance = {0};
    for (size_t i = 0u; i < NATIVE_COUNT; ++i) users[i] = &observation;
    CHECK(bvm_manifest_bind_natives(natives, NATIVE_COUNT, users));
    for (size_t i = 0u; i < NATIVE_COUNT; ++i) bindings[i] = &natives[i];

    static const uint32_t grants[] = {101u, 102u, 103u};
    const struct bvm_package_authority authority = {
        .interface_id = BVM_MANIFEST_INTERFACE_ID,
        .entries = bvm_manifest_entries,
        .entry_count = BVM_MANIFEST_ENTRY_COUNT,
        .natives = natives,
        .native_count = NATIVE_COUNT,
        .grants = grants,
        .grant_count = 3u,
        .package_limit = sizeof(package),
    };
    const struct bvm_package_storage storage = {
        .stack = stack, .stack_capacity = STACK_CAPACITY,
        .data = data, .data_capacity = DATA_CAPACITY,
        .bindings = bindings, .binding_capacity = NATIVE_COUNT,
    };
    CHECK(bvm_package_verify(&view, package, sizeof(package), &authority, &storage,
                            scratch, sizeof(scratch)) == BVM_PACKAGE_ACCEPT);
    CHECK(bvm_package_init(&instance, &view) == BVM_OK);
    CHECK(bvm_exec_entry(&instance, NULL, BVM_CALL_THREAD, NULL, 0u) == BVM_OK);
    struct bvm_package_results results = bvm_package_results(&instance);
    CHECK(results.count == 1u && bvm_cell_as_i32(results.cells[0]) == 17);
    CHECK(observation.probe_calls == 1u && observation.probe_enabled);
    CHECK(observation.probe_threshold == INT32_MIN && observation.probe_period == UINT32_MAX);
    CHECK(observation.combine_calls == 1u && observation.combine_prefix == 7);
    CHECK(observation.combine_flag);
    CHECK(observation.record_calls == 1u && observation.record_period == UINT32_MAX);
    CHECK(observation.record_threshold == INT32_MIN && observation.record_enabled);
    CHECK(observation.seen_user == &observation);

    CHECK(bvm_exec_entry(&instance, &(uint32_t){1u}, BVM_CALL_THREAD, NULL, 0u) == BVM_OK);
    results = bvm_package_results(&instance);
    CHECK(results.count == 1u && bvm_cell_as_i32(results.cells[0]) == -9);
    CHECK(observation.probe_calls == 2u && !observation.probe_enabled);
    CHECK(observation.probe_threshold == INT32_MAX && observation.probe_period == 0u);
    CHECK(observation.combine_calls == 2u && observation.combine_prefix == -9);
    CHECK(!observation.combine_flag);
    CHECK(observation.record_calls == 2u && observation.record_period == 0u);
    CHECK(observation.record_threshold == INT32_MAX && !observation.record_enabled);
    return 0;
}
