#include "device.h"
#include "policy.h"

#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

/* Ends in the starting policy state: normal mode, fan and fault off, no
 * restart delay, and last reported status zero. Warm VMs can run it again. */
static const struct device_sample scenario[] = {
    /* temperature, low power, sensor failed, acknowledge, heartbeat */
    {24, false, false, false, true},
    {29, false, false, false, false},
    {30, false, false, false, false},
    {27, false, false, false, false},
    {26, false, false, false, false},
    {36, true,  false, false, false},
    {35, true,  false, false, false},
    {34, true,  false, false, false},
    {35, true,  false, false, false},
    {31, true,  false, false, false},
    {36, true,  true,  false, false},
    {36, true,  true,  true,  false},
    {36, true,  false, false, false},
    {36, true,  false, true,  false},
    {36, true,  true,  false, false},
    {36, true,  false, true,  false},
    {36, true,  false, false, false},
    {36, true,  false, false, false},
    {34, true,  false, false, true},
    {30, true,  false, false, false},
    {31, false, false, false, false},
    {30, false, false, false, false},
    {30, false, false, false, false},
    {26, false, false, false, false},
    {25, false, false, false, false},
    {27, false, false, false, false},
};

K_THREAD_STACK_DEFINE(policy_stack, 2048);
static struct k_thread policy_thread;
static struct device_output trace[ARRAY_SIZE(scenario)];
static bool completed;

static void run_scenario(void *unused1, void *unused2, void *unused3)
{
    (void)unused1;
    (void)unused2;
    (void)unused3;
    bool low_power = false;

    for (size_t i = 0; i < ARRAY_SIZE(scenario); ++i) {
        const struct device_sample *const sample = &scenario[i];
        device_begin_tick(sample);
        if (sample->low_power != low_power) {
            low_power = sample->low_power;
            if (!policy_set_low_power(low_power)) {
                return;
            }
        }
        if (!policy_tick()) {
            return;
        }
        trace[i] = device_get_output();
    }
    completed = true;
}

static bool run_pass(const char *label)
{
    completed = false;
    /* Starting a new thread refills the same stack with Zephyr's watermark
     * pattern. Inspect it after join so console output is not measured. */
    k_tid_t worker = k_thread_create(&policy_thread, policy_stack,
                                    K_THREAD_STACK_SIZEOF(policy_stack), run_scenario,
                                    NULL, NULL, NULL, K_PRIO_PREEMPT(1), 0u, K_NO_WAIT);
    if (k_thread_join(worker, K_FOREVER) != 0 || !completed) {
        return false;
    }
    size_t unused;
    if (k_thread_stack_space_get(worker, &unused) != 0) {
        return false;
    }
    printk("STACK %s %zu/%zu\n", label, policy_thread.stack_info.size - unused,
           policy_thread.stack_info.size);
    for (size_t i = 0; i < ARRAY_SIZE(trace); ++i) {
        const struct device_output result = trace[i];
        printk("TRACE %s %zu %u %u %d\n", label, i, (unsigned int)result.fan,
               (unsigned int)result.fault, result.reported ? (int)result.report : -1);
    }
    return true;
}

int main(void)
{
    if (!run_pass("first") || !run_pass("steady")) {
        printk("CONTROLLER FAILED\n");
        return 1;
    }
    printk("CONTROLLER DONE\n");
    return 0;
}
