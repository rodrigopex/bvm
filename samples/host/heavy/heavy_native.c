#include "heavy_native.h"

static bool pop_pair(struct bvm_native_stack *frame, int32_t *left, int32_t *right)
{
    uint32_t left_cell, right_cell;

    if (!bvm_native_pop(frame, &right_cell) || !bvm_native_pop(frame, &left_cell)) {
        return false;
    }
    *left = bvm_cell_as_i32(left_cell);
    *right = bvm_cell_as_i32(right_cell);
    return true;
}

static int push_i32(struct bvm_native_stack *frame, int64_t value)
{
    if (value < INT32_MIN || value > INT32_MAX) {
        return -1;
    }
    return bvm_native_push(frame, (uint32_t)value) ? 1 : -1;
}

bool heavy_even(void *user, int32_t value)
{
    (void)user;
    return value % 2 == 0;
}

int heavy_add(struct bvm_native_stack *frame, void *user)
{
    (void)user;
    int32_t left, right;

    if (!pop_pair(frame, &left, &right)) {
        return -1;
    }
    return push_i32(frame, (int64_t)left + right);
}

int heavy_sub(struct bvm_native_stack *frame, void *user)
{
    (void)user;
    int32_t left, right;

    if (!pop_pair(frame, &left, &right)) {
        return -1;
    }
    return push_i32(frame, (int64_t)left - right);
}

int heavy_mul(struct bvm_native_stack *frame, void *user)
{
    (void)user;
    int32_t left, right;

    if (!pop_pair(frame, &left, &right)) {
        return -1;
    }
    return push_i32(frame, (int64_t)left * right);
}

int heavy_equal(struct bvm_native_stack *frame, void *user)
{
    (void)user;
    int32_t left, right;

    if (!pop_pair(frame, &left, &right)) {
        return -1;
    }
    return bvm_native_push(frame, left == right) ? 1 : -1;
}

int heavy_less(struct bvm_native_stack *frame, void *user)
{
    (void)user;
    int32_t left, right;

    if (!pop_pair(frame, &left, &right)) {
        return -1;
    }
    return bvm_native_push(frame, left < right) ? 1 : -1;
}
