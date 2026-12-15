#include "bvm_behavior_calculator.h"
#include "calculator_native.h"

#include <inttypes.h>
#include <zephyr/sys/printk.h>

static bool pop_operands(struct bvm_native_stack *frame, int32_t *left,
                         int32_t *right) {
  uint32_t right_bits;
  uint32_t left_bits;
  /* The right operand was pushed last. */
  if (!bvm_native_pop(frame, &right_bits) ||
      !bvm_native_pop(frame, &left_bits)) {
    return false;
  }
  *left = bvm_cell_as_i32(left_bits);
  *right = bvm_cell_as_i32(right_bits);
  return true;
}

static int push_i32(struct bvm_native_stack *frame, int32_t result) {
  return bvm_native_push(frame, (uint32_t)result) ? 1 : -1;
}

int native_add(struct bvm_native_stack *frame, void *user) {
  (void)user;
  int32_t left, right, result;
  return pop_operands(frame, &left, &right) &&
                 !__builtin_add_overflow(left, right, &result)
             ? push_i32(frame, result)
             : -1;
}

int native_sub(struct bvm_native_stack *frame, void *user) {
  (void)user;
  int32_t left, right, result;
  return pop_operands(frame, &left, &right) &&
                 !__builtin_sub_overflow(left, right, &result)
             ? push_i32(frame, result)
             : -1;
}

int native_mul(struct bvm_native_stack *frame, void *user) {
  (void)user;
  int32_t left, right, result;
  return pop_operands(frame, &left, &right) &&
                 !__builtin_mul_overflow(left, right, &result)
             ? push_i32(frame, result)
             : -1;
}

int native_div(struct bvm_native_stack *frame, void *user) {
  (void)user;
  int32_t left, right;
  return pop_operands(frame, &left, &right) && right != 0 &&
                 !(left == INT32_MIN && right == -1)
             ? push_i32(frame, left / right)
             : -1;
}

int native_minus(struct bvm_native_stack *frame, void *user) {
  (void)user;
  uint32_t bits;
  int32_t result;
  return bvm_native_pop(frame, &bits) &&
                 !__builtin_sub_overflow(0, bvm_cell_as_i32(bits), &result)
             ? push_i32(frame, result)
             : -1;
}

int native_print(struct bvm_native_stack *frame, void *user) {
  (void)user;
  uint32_t bits;
  if (!bvm_native_pop(frame, &bits)) {
    return -1;
  }
  printk("%" PRId32 "\n", bvm_cell_as_i32(bits));
  return 0;
}

int main(void) {
  const enum bvm_status status = bvm_exec_inst(&bvm_behavior_calculator, BVM_CALL_THREAD);
  if (status != BVM_OK) {
    printk("BVM execution failed: %d\n", (int)status);
    return 1;
  }
  return 0;
}
