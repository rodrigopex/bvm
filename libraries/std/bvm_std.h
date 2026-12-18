#ifndef BVM_STD_H
#define BVM_STD_H

#include "bvm.h"

static inline bool bvm_std_pop2(struct bvm_native_stack *frame, uint32_t *left,
                                uint32_t *right)
{
    return bvm_native_pop(frame, right) && bvm_native_pop(frame, left);
}

static inline int bvm_std_push_i32(struct bvm_native_stack *frame, int64_t value)
{
    if (value < INT32_MIN || value > INT32_MAX) {
        return -1;
    }
    return bvm_native_push(frame, (uint32_t)value) ? 1 : -1;
}

static inline int bvm_std_push_u32(struct bvm_native_stack *frame, uint64_t value)
{
    if (value > UINT32_MAX) {
        return -1;
    }
    return bvm_native_push(frame, (uint32_t)value) ? 1 : -1;
}

/* Keep each frame entry statically bound to one operation. Widen before doing
 * arithmetic; products of two i32 or two u32 values fit their widened type.
 * Guard unsigned subtraction before evaluating it, regardless of promotions. */
#define BVM_STD_ARITHMETIC(type, name, wide, decode, guard, op)                 \
    static inline int bvm_std_##type##_##name(struct bvm_native_stack *frame,  \
                                              void *user)                      \
    {                                                                         \
        uint32_t left_bits, right_bits;                                       \
        (void)user;                                                           \
        if (!bvm_std_pop2(frame, &left_bits, &right_bits)) {                    \
            return -1;                                                        \
        }                                                                     \
        const wide left = decode(left_bits), right = decode(right_bits);      \
        if (guard) {                                                          \
            return -1;                                                        \
        }                                                                     \
        return bvm_std_push_##type(frame, left op right);                     \
    }

BVM_STD_ARITHMETIC(i32, add, int64_t, bvm_cell_as_i32, false, +)
BVM_STD_ARITHMETIC(i32, sub, int64_t, bvm_cell_as_i32, false, -)
BVM_STD_ARITHMETIC(i32, mul, int64_t, bvm_cell_as_i32, false, *)
BVM_STD_ARITHMETIC(i32, div, int64_t, bvm_cell_as_i32, right == 0, /)
BVM_STD_ARITHMETIC(u32, add, uint64_t, (uint64_t), false, +)
BVM_STD_ARITHMETIC(u32, sub, uint64_t, (uint64_t), left < right, -)
BVM_STD_ARITHMETIC(u32, mul, uint64_t, (uint64_t), false, *)
BVM_STD_ARITHMETIC(u32, div, uint64_t, (uint64_t), right == 0, /)

#undef BVM_STD_ARITHMETIC

#define BVM_STD_COMPARISON(type, ctype, decode, name, op)                      \
    static inline int bvm_std_##type##_##name(struct bvm_native_stack *frame,  \
                                              void *user)                      \
    {                                                                         \
        uint32_t left_bits, right_bits;                                       \
        (void)user;                                                           \
        if (!bvm_std_pop2(frame, &left_bits, &right_bits)) {                    \
            return -1;                                                        \
        }                                                                     \
        const ctype left = decode(left_bits), right = decode(right_bits);      \
        return bvm_native_push(frame, left op right ? 1u : 0u) ? 1 : -1;       \
    }

#define BVM_STD_COMPARISONS(type, ctype, decode)             \
    BVM_STD_COMPARISON(type, ctype, decode, eq, ==)         \
    BVM_STD_COMPARISON(type, ctype, decode, ne, !=)         \
    BVM_STD_COMPARISON(type, ctype, decode, lt, <)          \
    BVM_STD_COMPARISON(type, ctype, decode, le, <=)         \
    BVM_STD_COMPARISON(type, ctype, decode, gt, >)          \
    BVM_STD_COMPARISON(type, ctype, decode, ge, >=)

BVM_STD_COMPARISONS(i32, int32_t, bvm_cell_as_i32)
BVM_STD_COMPARISONS(u32, uint32_t, (uint32_t))

#undef BVM_STD_COMPARISONS
#undef BVM_STD_COMPARISON

#endif
