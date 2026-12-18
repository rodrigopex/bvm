#ifndef TEST_KERNEL_H
#define TEST_KERNEL_H
#include <stdbool.h>
#include <stdint.h>
typedef void *k_tid_t;
bool k_is_in_isr(void);
bool k_is_pre_kernel(void);
bool k_can_yield(void);
k_tid_t k_current_get(void);
/* Wide result intentionally exercises rejection before target narrowing. */
int64_t k_msleep(int32_t duration);
#endif
