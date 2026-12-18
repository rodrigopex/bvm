/* Build the real sample calling path with host stubs. This is not a Zephyr run.
 * TEST_SAMPLE_FAIL_CLOSED: the shipped sample, whose qualify refuses.
 * TEST_SAMPLE_QUALIFIED_ADMISSION: a build-tree copy whose qualify accepts,
 * linked to a corrupted preload, so initial admission fails after provisioning. */
#include "bvm_machine_sleeper.c"
#define main bvm_msleep_sample_main
#ifdef TEST_SAMPLE_QUALIFIED_ADMISSION
#include "qualified_main.c"
#else
#include "../samples/zephyr/msleep/main.c"
#endif
#undef main

static int thread_token;
static unsigned int sleeps;
bool k_is_in_isr(void) { return false; }
bool k_is_pre_kernel(void) { return false; }
bool k_can_yield(void) { return true; }
k_tid_t k_current_get(void) { return &thread_token; }
int64_t k_msleep(int32_t duration)
{
    (void)duration;
    ++sleeps;
    return 0;
}
int main(void)
{
    const int status = bvm_msleep_sample_main();
#ifdef TEST_SAMPLE_QUALIFIED_ADMISSION
    /* The sample must release its stack-local policy loan by deinitializing. */
    return status == (int)BVM_ERR_ADMISSION && sleeps == 0 &&
        lz_vm_object_7_sleeper.private_self == NULL ? 0 : 1;
#else
    return status == (int)BVM_ERR_ARGUMENT && sleeps == 0 ? 0 : 1;
#endif
}
