#ifndef MSLEEP_APP_H
#define MSLEEP_APP_H
#include <stdint.h>
int32_t app_duration(void *user, uint32_t value);
void app_remaining(void *user, int32_t value);
#endif
