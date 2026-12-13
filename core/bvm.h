#ifndef BVM_H
#define BVM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum bvm_status {
    BVM_OK = 0,
    BVM_ERR_ARGUMENT,
    BVM_ERR_BUSY,
    BVM_ERR_OPCODE,
    BVM_ERR_OPERAND,
    BVM_ERR_BRANCH,
    BVM_ERR_STACK,
    BVM_ERR_DATA,
    BVM_ERR_NATIVE,
    BVM_ERR_NATIVE_EFFECT,
    BVM_ERR_NO_HALT
};

struct bvm_native_stack;
typedef int (*bvm_native_fn_t)(struct bvm_native_stack *stack, void *user);

struct bvm_native {
    bvm_native_fn_t call;
    void *user;
    uint16_t args;
    uint16_t results;
};

struct bvm {
    const uint8_t *code;
    size_t code_size;
    uint32_t *stack;
    size_t stack_capacity;
    uint32_t *data;
    size_t data_capacity;
    const struct bvm_native *natives;
    size_t native_count;
    /* VM-owned fields; initialize to zero. Read results only after BVM_OK. */
    size_t result_count;
    bool busy;
};

/* Trusted fixtures only. Calls and result reads require caller serialization. */
enum bvm_status bvm_execute(struct bvm *vm);

/* Use the frame supplied to the active wrapper. Pop all arguments before
 * pushing results. Failures are sticky. */
bool bvm_native_pop(struct bvm_native_stack *stack, uint32_t *cell);
bool bvm_native_push(struct bvm_native_stack *stack, uint32_t cell);

/* Decode a two's-complement wire value without an out-of-range signed cast. */
static inline int32_t bvm_cell_as_i32(uint32_t cell)
{
    if (cell <= (uint32_t)INT32_MAX) {
        return (int32_t)cell;
    }
    const uint32_t distance_from_max = (uint32_t)UINT32_MAX - cell;
    return -1 - (int32_t)distance_from_max;
}

#endif
