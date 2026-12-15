#include "bvm_manifest.h"
#include "sampling.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const uint8_t embedded_package[] = {
#include "package.inc"
};

enum {
    PACKAGE_CAPACITY = 1024,
    STACK_CAPACITY = 32,
    DATA_CAPACITY = 32,
    BINDING_CAPACITY = BVM_MANIFEST_NATIVE_COUNT,
    SCRATCH_CAPACITY = 4096
};

static int read_bytes(const char *path, uint8_t *bytes, size_t capacity, size_t *size)
{
    FILE *const file = fopen(path, "rb");
    if (file == NULL) return 0;
    *size = fread(bytes, 1u, capacity, file);
    const int too_large = *size == capacity && fgetc(file) != EOF;
    const int failed = ferror(file);
    const int closed = fclose(file);
    return !too_large && !failed && closed == 0 && *size != 0u;
}

static int run_entry(struct bvm_package_instance *instance, uint32_t id,
                     struct sampling *sampling, int32_t *application_status)
{
    const enum bvm_status result = sampling_invoke(instance, id, application_status);
    if (result != BVM_OK) {
        (void)fprintf(stderr, "entry %u VM status %d\n", (unsigned int)id, (int)result);
        return 0;
    }
    (void)printf("entry=%u app_status=%d period=%u threshold=%d present=%u started=%u calls=%u\n",
                 (unsigned int)id, (int)*application_status,
                 (unsigned int)sampling->period_ms, (int)sampling->threshold,
                 sampling->threshold_configured ? 1u : 0u,
                 sampling->started ? 1u : 0u, (unsigned int)sampling->calls);
    return 1;
}

int main(int argc, char **argv)
{
    uint8_t package[PACKAGE_CAPACITY];
    uint8_t scratch[SCRATCH_CAPACITY];
    uint32_t stack[STACK_CAPACITY];
    uint32_t data[DATA_CAPACITY];
    struct bvm_native_authority natives[BINDING_CAPACITY];
    const struct bvm_native_authority *bindings[BINDING_CAPACITY];
    struct bvm_verified_package view = {0};
    struct bvm_package_instance instance = {0};
    struct sampling sampling = {0};
    int32_t application_status = 0;
    size_t package_size = 0u;

    if (!sampling_start_validation() || !sampling_fault_selector_validation()) {
        (void)fprintf(stderr, "sampling state validation failed\n");
        return EXIT_FAILURE;
    }
    struct sampling narrow = {0};
    if (sampling_set_narrow_period(&narrow, 255) != 0 || narrow.period_ms != 255u ||
        sampling_set_narrow_period(&narrow, 256) != -ERANGE || narrow.period_ms != 255u ||
        narrow.calls != 0u || narrow.physical_calls != 1u) {
        (void)fprintf(stderr, "narrowing validation failed\n");
        return EXIT_FAILURE;
    }
    if (argc != 2 || !read_bytes(argv[1], package, sizeof(package), &package_size)) {
        (void)fprintf(stderr, "usage: bvm_native_setup_test PACKAGE.bvmp\n");
        return EXIT_FAILURE;
    }
    if (package_size != sizeof(embedded_package) ||
        memcmp(package, embedded_package, sizeof(embedded_package)) != 0) {
        (void)fprintf(stderr, "standalone package differs from C embedding\n");
        return EXIT_FAILURE;
    }
    void *users[BVM_MANIFEST_NATIVE_COUNT];
    for (size_t i = 0u; i < BVM_MANIFEST_NATIVE_COUNT; ++i) users[i] = &sampling;
    if (!bvm_manifest_bind_natives(natives, BINDING_CAPACITY, users)) return EXIT_FAILURE;
    for (size_t i = 0u; i < BINDING_CAPACITY; ++i) bindings[i] = &natives[i];

    static const uint32_t grants[] = {11u, 12u, 13u, 21u};
    const struct bvm_package_authority authority = {
        .interface_id = BVM_MANIFEST_INTERFACE_ID,
        .entries = bvm_manifest_entries,
        .entry_count = BVM_MANIFEST_ENTRY_COUNT,
        .natives = natives,
        .native_count = BVM_MANIFEST_NATIVE_COUNT,
        .grants = grants,
        .grant_count = (uint16_t)(sizeof(grants) / sizeof(grants[0])),
        .package_limit = sizeof(package),
    };
    const struct bvm_package_storage storage = {
        .stack = stack, .stack_capacity = sizeof(stack) / sizeof(stack[0]),
        .data = data, .data_capacity = sizeof(data) / sizeof(data[0]),
        .bindings = bindings, .binding_capacity = sizeof(bindings) / sizeof(bindings[0]),
    };
    if (bvm_package_verify(&view, package, package_size, &authority, &storage,
                           scratch, sizeof(scratch)) != BVM_PACKAGE_ACCEPT ||
        bvm_package_init(&instance, &view) != BVM_OK) {
        (void)fprintf(stderr, "package admission failed\n");
        return EXIT_FAILURE;
    }

    if (!run_entry(&instance, 0u, &sampling, &application_status) ||
        application_status != 0 || !sampling.started || !sampling.threshold_configured ||
        sampling.threshold != 35 ||
        !run_entry(&instance, 1u, &sampling, &application_status) ||
        application_status != 0 || sampling.period_ms != 10000u ||
        !run_entry(&instance, 2u, &sampling, &application_status) ||
        application_status != 0 || sampling.period_ms != 1000u) {
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
