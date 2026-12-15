#include "bvm_behavior_setup.h"
#include "setup_native.h"

#include <inttypes.h>
#include <stdio.h>

static uint32_t sampling_period_ms;

void setup_set_period(void *user, uint32_t period_ms)
{
    (void)user;
    sampling_period_ms = period_ms;
}

int main(void)
{
    const enum bvm_status status =
        bvm_exec_inst(&bvm_behavior_setup, BVM_CALL_THREAD);
    if (status != BVM_OK) {
        fprintf(stderr, "Setup failed: %d\n", (int)status);
        return 1;
    }
    printf("Sampling period: %" PRIu32 " ms\n", sampling_period_ms);
    return 0;
}
