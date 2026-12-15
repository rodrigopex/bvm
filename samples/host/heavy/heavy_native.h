#ifndef HEAVY_NATIVE_H
#define HEAVY_NATIVE_H

#include "bvm.h"

void heavy_publish(void *user, int32_t job, int32_t result, int32_t letter_sum);
bool heavy_even(void *user, int32_t value);
int heavy_add(struct bvm_native_stack *frame, void *user);
int heavy_sub(struct bvm_native_stack *frame, void *user);
int heavy_mul(struct bvm_native_stack *frame, void *user);
int heavy_equal(struct bvm_native_stack *frame, void *user);
int heavy_less(struct bvm_native_stack *frame, void *user);

#endif
