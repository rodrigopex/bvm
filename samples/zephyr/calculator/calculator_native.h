#ifndef CALCULATOR_NATIVE_H
#define CALCULATOR_NATIVE_H

#include "bvm.h"

int native_add(struct bvm_native_stack *frame, void *user);
int native_sub(struct bvm_native_stack *frame, void *user);
int native_mul(struct bvm_native_stack *frame, void *user);
int native_div(struct bvm_native_stack *frame, void *user);
int native_minus(struct bvm_native_stack *frame, void *user);
int native_print(struct bvm_native_stack *frame, void *user);

#endif
