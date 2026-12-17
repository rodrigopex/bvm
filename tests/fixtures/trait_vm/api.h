#ifndef TRAIT_VM_API_H
#define TRAIT_VM_API_H
#include "bvm.h"
uint32_t counter_step(void *user, uint32_t value);
int counter_frame(struct bvm_native_stack *stack, void *user);
#endif
