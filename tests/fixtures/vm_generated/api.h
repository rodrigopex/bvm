#ifndef VM_GENERATED_API_H
#define VM_GENERATED_API_H
#include <stdint.h>
uint32_t machine_step(void *user, uint32_t value);
uint32_t machine_observe(void *user, uint32_t value);
#endif
