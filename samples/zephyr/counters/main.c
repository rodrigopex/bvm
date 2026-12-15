#include "counter_native.h"

#ifdef BVM_SEPARATE_COUNTERS
#include "bvm_behavior_plus_one.h"
#include "bvm_behavior_plus_two.h"
#else
#include "bvm_behavior_shared.h"
#endif

#include <inttypes.h>
#include <zephyr/sys/printk.h>

uint32_t counter_add(void *user, uint32_t total, uint32_t amount)
{
    (void)user;
    return total + amount;
}

void counter_print(void *user, uint32_t total)
{
    (void)user;
    printk("Counter: %" PRIu32 "\n", total);
}

int main(void)
{
    for (unsigned int i = 0; i < 2u; ++i) {
#ifdef BVM_SEPARATE_COUNTERS
        if (bvm_exec_inst(&bvm_behavior_plus_one, BVM_CALL_THREAD) != BVM_OK ||
            bvm_exec_inst(&bvm_behavior_plus_two, BVM_CALL_THREAD) != BVM_OK) {
#else
        if (bvm_exec_inst(&bvm_behavior_shared, BVM_CALL_THREAD) != BVM_OK ||
            bvm_exec_inst_entry(&bvm_behavior_shared, BVM_CALL_THREAD,
                               BVM_BEHAVIOR_SHARED_ENTRY_ADD_TWO) != BVM_OK) {
#endif
            printk("Counter execution failed\n");
            return 1;
        }
    }
    return 0;
}
