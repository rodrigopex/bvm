#include "bvm_internal.h"

#include <inttypes.h>
#include <stdio.h>

static const uint8_t counter_code[] = {
#include "counter.inc"
};

static int add_u32(struct bvm_native_stack *stack, void *user)
{
    uint32_t left;
    uint32_t right;
    (void)user;
    if (!bvm_native_pop(stack, &right)) {
        return -1;
    }
    if (!bvm_native_pop(stack, &left)) {
        return -1;
    }
    if (right > (uint32_t)UINT32_MAX - left) {
        return -1;
    }
    return bvm_native_push(stack, left + right) ? 1 : -1;
}

static int less_u32(struct bvm_native_stack *stack, void *user)
{
    uint32_t left;
    uint32_t right;
    (void)user;
    if (!bvm_native_pop(stack, &right)) {
        return -1;
    }
    if (!bvm_native_pop(stack, &left)) {
        return -1;
    }
    return bvm_native_push(stack, left < right ? 1u : 0u) ? 1 : -1;
}

static const struct bvm_native counter_natives[] = {
    {.call = &add_u32, .args = 2, .results = 1},
    {.call = &less_u32, .args = 2, .results = 1},
};

static bool step(struct bvm *vm, uint32_t count, uint32_t reached)
{
    if (bvm_exec_raw(vm) != BVM_OK || vm->result_count != 2 ||
        vm->stack[0] != count || vm->stack[1] != reached || vm->data[0] != count) {
        fprintf(stderr, "counter: expected count=%" PRIu32 ", reached=%" PRIu32 "\n",
                count, reached);
        return false;
    }
    printf("count=%" PRIu32 " reached=%" PRIu32 "\n", vm->stack[0], vm->stack[1]);
    return true;
}

int main(void)
{
    uint32_t stack_a[3];
    uint32_t stack_b[3];
    uint32_t counter_a = 0;
    uint32_t counter_b = 0;
    struct bvm a = {
        .code = counter_code, .code_size = sizeof(counter_code),
        .stack = stack_a, .stack_capacity = 3, .data = &counter_a, .data_capacity = 1,
        .natives = counter_natives, .native_count = 2,
    };
    struct bvm b = a;
    b.stack = stack_b;
    b.data = &counter_b;

    if (!step(&a, 1, 0) || !step(&a, 2, 0) || !step(&b, 1, 0) ||
        !step(&a, 3, 1) || !step(&a, 4, 1)) {
        return 1;
    }
    counter_b = UINT32_MAX - 1;
    if (!step(&b, UINT32_MAX, 1) || bvm_exec_raw(&b) != BVM_ERR_NATIVE ||
        b.result_count != 0 || b.busy || counter_b != UINT32_MAX || counter_a != 4) {
        fprintf(stderr, "counter: checked overflow or instance isolation failed\n");
        return 1;
    }
    return 0;
}
