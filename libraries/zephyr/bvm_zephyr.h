#ifndef BVM_ZEPHYR_H
#define BVM_ZEPHYR_H

#include <limits.h>
#include <zephyr/kernel.h>
#include "bvm_vm.h"

/* Trusted application policy, immutable for the VM lifetime. No default
 * qualification is supplied. qualify must check the pinned kernel/config,
 * finite 0..L timeout conversions (including zero), thread priority/stack,
 * and EVERY co-exposed native sequence's preservation of sleep eligibility.
 * caller approves only a dedicated application-owned path, never callbacks.
 * Neither thread identity nor kernel probes discover application locks.
 * Hooks must be pure: they must not call VM or generated entry points.
 * Generated init/run report BUSY if a hook re-enters them; core calls made
 * from a hook cannot be detected because the core is not yet busy. */
struct bvm_zephyr_policy {
    k_tid_t thread;
    bool (*qualify)(const struct bvm_vm_config *config);
    bool (*caller)(void);
};

static inline bool bvm_zephyr_sleepable(void)
{
    return !k_is_in_isr() && !k_is_pre_kernel() && k_can_yield();
}

int bvm_zephyr_msleep(struct bvm_native_stack *frame, void *user);

/* Same-instance reentry must report BUSY before any policy hook runs, as the
 * core does. A run in a rejected context is the public side-effect-free state
 * query: it reports ARGUMENT/BUSY first, never executes and preserves input. */
static inline bool bvm_zephyr_busy(struct bvm_vm *vm)
{
    return bvm_vm_run(vm, BVM_CALL_OTHER) == BVM_ERR_BUSY;
}

static inline struct bvm_vm_load_result bvm_zephyr_init(
    struct bvm_vm *vm, const struct bvm_vm_config *config,
    const struct bvm_behavior_image *initial,
    const struct bvm_zephyr_policy *policy)
{
    const struct bvm_vm_load_result bad = {BVM_ERR_ARGUMENT, BVM_PACKAGE_CONFIGURATION};
    if (bvm_zephyr_busy(vm)) {
        return (struct bvm_vm_load_result){BVM_ERR_BUSY, BVM_PACKAGE_ACCEPT};
    }
    if (config == NULL || config->msleep == NULL || policy == NULL ||
        policy->thread == NULL || policy->qualify == NULL || policy->caller == NULL ||
        config->natives == NULL) {
        return bad;
    }
    const struct bvm_msleep_config *sleep = config->msleep;
    const struct bvm_native_authority *binding = NULL;
    for (uint16_t i = 0; i < config->native_count; ++i) {
        if (config->natives[i].id == BVM_MSLEEP_NATIVE_ID) {
            binding = &config->natives[i];
        }
    }
    /* Compare user identity before dereferencing it. Core checks the exact
     * descriptor signature/effect and config/backing disjointness as well. */
    if (binding == NULL || binding->call != bvm_zephyr_msleep ||
        binding->user != sleep || sleep->sleep_native_id != BVM_MSLEEP_NATIVE_ID ||
        sleep->max_call_ms == 0 || sleep->max_call_ms > INT32_MAX ||
        sleep->max_invocation_ms < sleep->max_call_ms ||
        !policy->qualify(config)) {
        return bad;
    }
    return bvm_vm_init(vm, config, initial);
}

static inline enum bvm_status bvm_zephyr_run(
    struct bvm_vm *vm, const struct bvm_zephyr_policy *policy)
{
    if (bvm_zephyr_busy(vm)) {
        return BVM_ERR_BUSY;
    }
    if (policy == NULL || policy->caller == NULL ||
        k_current_get() != policy->thread || !bvm_zephyr_sleepable() ||
        !policy->caller()) {
        return BVM_ERR_CONTEXT;
    }
    return bvm_vm_run(vm, BVM_CALL_THREAD);
}
#endif
