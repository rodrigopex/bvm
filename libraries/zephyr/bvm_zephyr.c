#include "bvm_zephyr.h"

int bvm_zephyr_msleep(struct bvm_native_stack *frame, void *user)
{
    const struct bvm_msleep_config *sleep = user;
    uint32_t cell;
    if (sleep == NULL || !bvm_zephyr_sleepable() ||
        !bvm_native_pop(frame, &cell)) {
        return -1;
    }
    const int32_t duration = bvm_cell_as_i32(cell);
    if (duration < 0 || (uint32_t)duration > sleep->max_call_ms) {
        return -1;
    }
    /* Check before narrowing/publication; the completed effect cannot roll back. */
    const int64_t remaining = k_msleep(duration);
    if (remaining < INT32_MIN || remaining > INT32_MAX) {
        return -1;
    }
    return bvm_native_push(frame, (uint32_t)(int32_t)remaining) ? 1 : -1;
}
