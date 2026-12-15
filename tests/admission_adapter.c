#include "bvm_package.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int unused_native(struct bvm_native_stack *stack, void *user)
{
    (void)stack;
    (void)user;
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 3 || (strlen(argv[2]) % 2u) != 0u) {
        return 2;
    }
    const size_t size = strlen(argv[2]) / 2u;
    uint8_t bytes[256];
    if (size > sizeof(bytes)) {
        return 2;
    }
    for (size_t i = 0; i < size; ++i) {
        char pair[3] = {argv[2][2u * i], argv[2][2u * i + 1u], '\0'};
        char *end = NULL;
        const unsigned long value = strtoul(pair, &end, 16);
        if (end == pair || *end != '\0' || value > UINT8_MAX) {
            return 2;
        }
        bytes[i] = (uint8_t)value;
    }

    if (strcmp(argv[1], "typed") == 0 ||
        strcmp(argv[1], "typed-reversed") == 0 ||
        strcmp(argv[1], "unused-may-block") == 0 ||
        strcmp(argv[1], "typed-stack-short") == 0 ||
        strcmp(argv[1], "typed-scratch-short") == 0 ||
        strcmp(argv[1], "typed-package-short") == 0) {
        const uint8_t entry_types[] = {
            BVM_LITERAL_I32, BVM_LITERAL_BOOL, BVM_LITERAL_U32,
            BVM_LITERAL_I32, BVM_LITERAL_U32, BVM_LITERAL_BOOL,
        };
        uint8_t native_types[] = {
            BVM_LITERAL_BOOL, BVM_LITERAL_U32, BVM_LITERAL_U32, BVM_LITERAL_BOOL,
        };
        const uint8_t reversed_native_types[] = {
            BVM_LITERAL_U32, BVM_LITERAL_BOOL, BVM_LITERAL_U32, BVM_LITERAL_BOOL,
        };
        const struct bvm_entry_authority entry = {
            7u, BVM_PROFILE_THREAD, 2u, {3u, 3u, entry_types},
        };
        const uint8_t empty_types[] = {0u};
        const uint8_t unused_effect =
            strcmp(argv[1], "unused-may-block") == 0
                ? BVM_NATIVE_MAY_BLOCK : BVM_NATIVE_NONBLOCKING;
        if (strcmp(argv[1], "typed-reversed") == 0) {
            memcpy(native_types, reversed_native_types, sizeof(native_types));
        }
        const struct bvm_native_authority natives[] = {
            {300u, BVM_NATIVE_NONBLOCKING, {2u, 2u, native_types},
             unused_native, NULL},
            {301u, unused_effect, {0u, 0u, empty_types}, unused_native, NULL},
        };
        const uint32_t grants[] = {300u, 301u};
        const size_t stack_capacity =
            strcmp(argv[1], "typed-stack-short") == 0 ? 2u : 3u;
        const size_t scratch_capacity =
            strcmp(argv[1], "typed-scratch-short") == 0 ? 24u : 25u;
        const size_t package_limit =
            strcmp(argv[1], "typed-package-short") == 0 ? 90u : 91u;
        const struct bvm_package_authority authority = {
            .interface_id = 0x1003u, .entries = &entry, .entry_count = 1u,
            .natives = natives, .native_count = 2u,
            .grants = grants, .grant_count = 2u, .package_limit = package_limit,
        };
        uint32_t stack[3] = {0u, 0u, 0u};
        const struct bvm_native_authority *bindings[2] = {NULL, NULL};
        const struct bvm_package_storage storage = {
            stack, stack_capacity, NULL, 0u, bindings, 2u,
        };
        uint8_t scratch[32] = {0u};
        struct bvm_verified_package view = {0};
        printf("%d\n", (int)bvm_package_verify(
                           &view, bytes, size, &authority, &storage, scratch,
                           scratch_capacity));
        return 0;
    }

    if (strcmp(argv[1], "halt-shape") == 0 ||
        strcmp(argv[1], "named-exact") == 0 ||
        strcmp(argv[1], "named-scratch-short") == 0) {
        const bool halt_shape = strcmp(argv[1], "halt-shape") == 0;
        const size_t named_scratch =
            strcmp(argv[1], "named-scratch-short") == 0 ? 5u : 6u;
        const struct bvm_entry_authority entry = {
            42u, BVM_PROFILE_THREAD, halt_shape ? 2u : 1u, {0u, 0u, NULL},
        };
        const struct bvm_package_authority authority = {
            .interface_id = 0x1002u, .entries = &entry, .entry_count = 1u,
            .package_limit = halt_shape ? 70u : 64u,
        };
        uint32_t stack[1] = {0u};
        const struct bvm_package_storage storage = {
            halt_shape ? stack : NULL, halt_shape ? 1u : 0u,
            NULL, 0u, NULL, 0u,
        };
        uint8_t scratch[25] = {0u};
        struct bvm_verified_package view = {0};
        printf("%d\n", (int)bvm_package_verify(
                           &view, bytes, size, &authority, &storage, scratch,
                           halt_shape ? 25u : named_scratch));
        return 0;
    }

    uint8_t native_types[] = {BVM_LITERAL_U32, BVM_LITERAL_U32, BVM_LITERAL_U32};
    const uint8_t bad_native_types[] = {BVM_LITERAL_I32, BVM_LITERAL_U32,
                                        BVM_LITERAL_U32};
    uint8_t entry_types[] = {BVM_LITERAL_U32};
    uint32_t grant[] = {300u};
    uint16_t grant_count = 1u;
    size_t stack_capacity = 2u, data_capacity = 1u, binding_capacity = 1u;
    size_t scratch_size = 76u;
    uint16_t first_fuel = 6u, second_fuel = 4u;
    uint8_t effect = BVM_NATIVE_INLINE_SAFE;
    size_t package_limit = 129u;

    const char *scenario = argv[1];
    if (strcmp(scenario, "base") == 0 || strcmp(scenario, "exact") == 0 ||
        strcmp(scenario, "join") == 0 || strcmp(scenario, "join-valid") == 0) {
        if (strcmp(scenario, "join") == 0 ||
            strcmp(scenario, "join-valid") == 0) {
            package_limit = 133u;
            second_fuel = 6u;
        }
    } else if (strcmp(scenario, "signature") == 0) {
        memcpy(native_types, bad_native_types, sizeof(native_types));
    } else if (strcmp(scenario, "descriptor-only") == 0 ||
               strcmp(scenario, "fingerprint-only") == 0) {
    } else if (strcmp(scenario, "grant") == 0) {
        grant_count = 0u;
    } else if (strcmp(scenario, "data-short") == 0) {
        data_capacity = 0u;
    } else if (strcmp(scenario, "binding-short") == 0) {
        binding_capacity = 0u;
    } else if (strcmp(scenario, "stack-short") == 0) {
        stack_capacity = 1u;
    } else if (strcmp(scenario, "scratch-short") == 0) {
        scratch_size = 75u;
    } else if (strcmp(scenario, "fuel-short") == 0) {
        first_fuel = 5u;
    } else if (strcmp(scenario, "stack-claim") == 0 ||
               strcmp(scenario, "fuel-claim") == 0) {
        /* The package bytes carry the deliberately incorrect claim. */
    } else if (strcmp(scenario, "may-block") == 0 ||
               strcmp(scenario, "structural-first") == 0) {
        effect = BVM_NATIVE_MAY_BLOCK;
    } else if (strcmp(scenario, "nonblocking") == 0) {
        effect = BVM_NATIVE_NONBLOCKING;
    } else {
        return 2;
    }

    const uint8_t bool_to_u32[] = {BVM_LITERAL_BOOL, BVM_LITERAL_U32};
    uint32_t stack[3] = {0u, 0u, 0u};
    uint32_t data[2] = {0u, 0u};
    const struct bvm_native_authority *bindings[1] = {NULL};
    const struct bvm_entry_authority entries[] = {
        {0u, BVM_PROFILE_INLINE, first_fuel, {0u, 1u, entry_types}},
        {7u, BVM_PROFILE_THREAD, second_fuel, {1u, 1u, bool_to_u32}},
    };
    const struct bvm_native_authority native = {
        300u, effect, {2u, 1u, native_types}, unused_native, NULL,
    };
    const struct bvm_package_authority authority = {
        .interface_id = 0x1001u, .entries = entries, .entry_count = 2u,
        .natives = &native, .native_count = 1u,
        .grants = grant, .grant_count = grant_count, .package_limit = package_limit,
    };
    const struct bvm_package_storage storage = {
        stack_capacity == 0u ? NULL : stack, stack_capacity,
        data, data_capacity, bindings, binding_capacity,
    };
    uint8_t scratch[128] = {0u};
    struct bvm_verified_package view = {0};
    printf("%d\n", (int)bvm_package_verify(&view, bytes, size, &authority,
                                             &storage, scratch,
                                             scratch_size));
    return 0;
}
