#ifndef BVM_SAMPLE_SAMPLING_H
#define BVM_SAMPLE_SAMPLING_H

#include <stdbool.h>
#include <stdint.h>

#include "bvm.h"
#include "bvm_package.h"

enum { SAMPLING_TRACE_CAPACITY = 16 };

struct sampling {
    uint32_t period_ms;
    int32_t threshold;
    bool threshold_configured;
    bool started;
    uint32_t calls;
    uint32_t physical_calls;
    uint32_t trace[SAMPLING_TRACE_CAPACITY];
    uint32_t i32_eq_calls;
    uint32_t fault_i32_eq_call;
};

int32_t sampling_set_period(void *user, uint32_t period_ms);
int32_t sampling_set_threshold(void *user, int32_t threshold);
int32_t sampling_start(void *user);
bool sampling_probe(void *user, bool enabled, int32_t threshold, uint32_t period_ms);
void sampling_record(void *user, uint32_t period_ms, int32_t threshold, bool enabled);
int sampling_i32_eq_frame(struct bvm_native_stack *frame, void *user);
bool sampling_start_validation(void);
bool sampling_fault_selector_validation(void);
int32_t sampling_set_narrow_period(void *user, int32_t period);
enum bvm_status sampling_invoke(struct bvm_package_instance *instance, uint32_t id,
                                int32_t *application_status);

#endif
