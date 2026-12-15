#include "bvm_manifest.h"
#include "bvm_package_internal.h"
#include "sampling.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#define CHECK(condition) do { \
    if (!(condition)) { \
        (void)fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #condition); \
        return false; \
    } \
} while (0)

enum {
    PACKAGE_BYTES = 228,
    STACK_CELLS = 2,
    DATA_CELLS = 2,
    BINDINGS = BVM_MANIFEST_NATIVE_COUNT,
    SCRATCH_BYTES = 262
};

struct fixture {
    uint8_t bytes[PACKAGE_BYTES];
    uint8_t scratch[SCRATCH_BYTES];
    uint32_t stack[STACK_CELLS];
    uint32_t data[DATA_CELLS];
    struct bvm_native_authority natives[BINDINGS];
    const struct bvm_native_authority *bindings[BINDINGS];
    struct bvm_entry_authority entries[BVM_MANIFEST_ENTRY_COUNT];
    uint32_t grants[BINDINGS];
    struct bvm_package_authority authority;
    struct bvm_package_storage storage;
    struct bvm_verified_package view;
    struct bvm_package_instance instance;
    struct sampling sampling;
};

static int read_package(const char *path, uint8_t *bytes, size_t capacity, size_t *size)
{
    FILE *const file = fopen(path, "rb");
    if (file == NULL) return 0;
    *size = fread(bytes, 1u, capacity, file);
    const int overflow = *size == capacity && fgetc(file) != EOF;
    const int failed = ferror(file);
    const int closed = fclose(file);
    return !overflow && !failed && closed == 0 && *size == capacity;
}

static bool prepare(struct fixture *f, const char *package_path)
{
    memset(f, 0, sizeof(*f));
    CHECK(read_package(package_path, f->bytes, sizeof(f->bytes), &(size_t){0u}));
    void *users[BINDINGS];
    for (size_t i = 0u; i < BINDINGS; ++i) users[i] = &f->sampling;
    CHECK(bvm_manifest_bind_natives(f->natives, BINDINGS, users));
    for (size_t i = 0u; i < BINDINGS; ++i) {
        f->bindings[i] = &f->natives[i];
        f->grants[i] = f->natives[i].id;
    }
    memcpy(f->entries, bvm_manifest_entries, sizeof(f->entries));
    f->authority = (struct bvm_package_authority){
        .interface_id = BVM_MANIFEST_INTERFACE_ID,
        .entries = f->entries,
        .entry_count = BVM_MANIFEST_ENTRY_COUNT,
        .natives = f->natives,
        .native_count = BINDINGS,
        .grants = f->grants,
        .grant_count = BINDINGS,
        .package_limit = PACKAGE_BYTES,
    };
    f->storage = (struct bvm_package_storage){
        .stack = f->stack, .stack_capacity = STACK_CELLS,
        .data = f->data, .data_capacity = DATA_CELLS,
        .bindings = f->bindings, .binding_capacity = BINDINGS,
    };
    return true;
}

static bool verify_expected(struct fixture *f, size_t scratch_size,
                            enum bvm_package_admission expected)
{
    const struct sampling sample_before = f->sampling;
    const uint32_t stack_before[STACK_CELLS] = {f->stack[0], f->stack[1]};
    const uint32_t data_before[DATA_CELLS] = {f->data[0], f->data[1]};
    const struct bvm_native_authority *bindings_before[BINDINGS];
    memcpy(bindings_before, f->bindings, sizeof(bindings_before));
    const enum bvm_package_admission actual = bvm_package_verify(
        &f->view, f->bytes, sizeof(f->bytes), &f->authority, &f->storage,
        f->scratch, scratch_size);
    if (actual != expected) {
        (void)fprintf(stderr, "admission=%d expected=%d\n", (int)actual, (int)expected);
        return false;
    }
    if (memcmp(&sample_before, &f->sampling, sizeof(sample_before)) != 0 ||
        memcmp(stack_before, f->stack, sizeof(stack_before)) != 0 ||
        memcmp(data_before, f->data, sizeof(data_before)) != 0) {
        (void)fprintf(stderr, "verification changed live sample or VM state\n");
        return false;
    }
    if (expected != BVM_PACKAGE_ACCEPT &&
        memcmp(bindings_before, f->bindings, sizeof(bindings_before)) != 0) {
        (void)fprintf(stderr, "rejected verification changed resolved bindings\n");
        return false;
    }
    return true;
}

static bool admission_cases(const char *package_path)
{
    struct fixture f;
    CHECK(prepare(&f, package_path));
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_ACCEPT));

    CHECK(prepare(&f, package_path));
    f.authority.grant_count = BINDINGS - 1u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_CAPABILITY));

    CHECK(prepare(&f, package_path));
    f.entries[2].id = 3u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_INTERFACE));

    CHECK(prepare(&f, package_path));
    f.authority.package_limit = PACKAGE_BYTES - 1u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_CAPACITY));

    CHECK(prepare(&f, package_path));
    f.storage.data_capacity = DATA_CELLS - 1u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_DATA_CAPACITY));

    CHECK(prepare(&f, package_path));
    f.storage.binding_capacity = BINDINGS - 1u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_BINDING_CAPACITY));

    CHECK(prepare(&f, package_path));
    f.storage.stack_capacity = STACK_CELLS - 1u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_STACK_CAPACITY));

    CHECK(prepare(&f, package_path));
    CHECK(verify_expected(&f, SCRATCH_BYTES - 1u, BVM_PACKAGE_VERIFY_SCRATCH));

    CHECK(prepare(&f, package_path));
    f.entries[0].fuel_ceiling = 17u;
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_FUEL_CAPACITY));
    return true;
}

static bool execution_cases(const char *package_path)
{
    struct fixture f;
    int32_t output = 777;
    CHECK(sampling_start_validation());
    CHECK(sampling_fault_selector_validation());
    CHECK(prepare(&f, package_path));
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_ACCEPT));
    CHECK(bvm_package_init(&f.instance, &f.view) == BVM_OK);
    f.sampling.i32_eq_calls = UINT32_MAX;
    CHECK(sampling_invoke(&f.instance, 0u, &output) == BVM_OK && output == 0);
    CHECK(f.sampling.started && f.sampling.calls == 3u);
    CHECK(f.sampling.i32_eq_calls == 1u);
    CHECK(f.sampling.trace[0] == 11u && f.sampling.trace[1] == 12u &&
          f.sampling.trace[2] == 13u);
    const struct bvm_package_results published = bvm_package_results(&f.instance);
    CHECK(published.count == 1u);
    const uint32_t published_scalar = published.cells[0];
    output = 888;
    CHECK(sampling_invoke(&f.instance, 0u, NULL) == BVM_ERR_ARGUMENT);
    const struct bvm_package_results preserved = bvm_package_results(&f.instance);
    CHECK(preserved.count == 1u && preserved.cells[0] == published_scalar);
    CHECK(output == 888 && f.sampling.calls == 3u);
    CHECK(preserved.cells[0] == published_scalar);

    f.sampling.started = false;
    f.sampling.fault_i32_eq_call = f.sampling.i32_eq_calls + 2u;
    output = 1234;
    CHECK(sampling_invoke(&f.instance, 0u, &output) == BVM_ERR_NATIVE_FAULT);
    CHECK(output == 1234);
    CHECK(bvm_package_results(&f.instance).count == 0u);
    CHECK(f.sampling.period_ms == 1000u);
    CHECK(f.sampling.threshold == 35 && f.sampling.threshold_configured &&
          !f.sampling.started);
    CHECK(f.sampling.calls == 5u);
    CHECK(f.sampling.trace[3] == 11u && f.sampling.trace[4] == 12u);

    f.sampling.fault_i32_eq_call = 0u;
    CHECK(sampling_invoke(&f.instance, 1u, &output) == BVM_OK && output == 0);
    CHECK(f.sampling.period_ms == 10000u);
    CHECK(sampling_invoke(&f.instance, 2u, &output) == BVM_OK && output == 0);
    CHECK(f.sampling.period_ms == 1000u);
    CHECK(f.sampling.calls == 7u);
    CHECK(bvm_exec_entry(&f.instance, NULL, BVM_CALL_INLINE, NULL, 0u) ==
          BVM_ERR_CONTEXT);
    CHECK(bvm_exec_entry(&f.instance, &(uint32_t){99u}, BVM_CALL_THREAD,
                             NULL, 0u) == BVM_ERR_NO_ENTRY);
    return true;
}

static bool application_error_case(const char *package_path, bool fail_period)
{
    struct fixture f;
    CHECK(prepare(&f, package_path));
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_ACCEPT));
    CHECK(bvm_package_init(&f.instance, &f.view) == BVM_OK);
    int32_t result = 1234;
    CHECK(sampling_invoke(&f.instance, 0u, &result) == BVM_OK);
    CHECK(result == -ERANGE);
    CHECK(!f.sampling.started);
    CHECK(f.sampling.calls == (fail_period ? 1u : 2u));
    CHECK(f.sampling.period_ms == (fail_period ? 0u : 1000u));
    CHECK(!f.sampling.threshold_configured && f.sampling.threshold == 0);
    CHECK(f.sampling.trace[0] == 11u);
    CHECK(fail_period || f.sampling.trace[1] == 12u);
    return true;
}

static bool stale_interface_case(const char *package_path)
{
    struct fixture f;
    CHECK(prepare(&f, package_path));
    f.stack[0] = UINT32_C(0x12345678);
    f.stack[1] = UINT32_C(0x9abcdef0);
    f.data[0] = UINT32_C(0x13572468);
    f.data[1] = UINT32_C(0x24681357);
    const struct sampling before = f.sampling;
    const uint32_t stack_before[STACK_CELLS] = {f.stack[0], f.stack[1]};
    const uint32_t data_before[DATA_CELLS] = {f.data[0], f.data[1]};
    const struct bvm_native_authority *bindings_before[BINDINGS];
    memcpy(bindings_before, f.bindings, sizeof(bindings_before));
    CHECK(verify_expected(&f, sizeof(f.scratch), BVM_PACKAGE_INTERFACE));
    CHECK(memcmp(&before, &f.sampling, sizeof(before)) == 0);
    CHECK(memcmp(stack_before, f.stack, sizeof(stack_before)) == 0);
    CHECK(memcmp(data_before, f.data, sizeof(data_before)) == 0);
    CHECK(memcmp(bindings_before, f.bindings, sizeof(bindings_before)) == 0);
    return true;
}

int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3) {
        (void)fprintf(stderr, "usage: native_setup_conformance PACKAGE.bvmp [app-error|period-error]\n");
        return 2;
    }
    if (argc == 3) {
        if (strcmp(argv[2], "stale") == 0) {
            return stale_interface_case(argv[1]) ? 0 : 1;
        }
        if (strcmp(argv[2], "app-error") == 0) {
            return application_error_case(argv[1], false) ? 0 : 1;
        }
        if (strcmp(argv[2], "period-error") == 0) {
            return application_error_case(argv[1], true) ? 0 : 1;
        }
        return 2;
    }
    return admission_cases(argv[1]) && execution_cases(argv[1]) ? 0 : 1;
}
