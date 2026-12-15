#ifndef COUNTER_NATIVE_H
#define COUNTER_NATIVE_H

#include <stdint.h>

uint32_t counter_add(void *user, uint32_t total, uint32_t amount);
void counter_print(void *user, uint32_t total);

#endif
