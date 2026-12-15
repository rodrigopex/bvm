#ifndef BVM_TEST_NATIVE_ADAPTER_API_H
#define BVM_TEST_NATIVE_ADAPTER_API_H

#include <stdbool.h>
#include <stdint.h>

struct adapter_observation {
    bool probe_enabled;
    int32_t probe_threshold;
    uint32_t probe_period;
    int32_t combine_prefix;
    bool combine_flag;
    uint32_t record_period;
    int32_t record_threshold;
    bool record_enabled;
    unsigned int probe_calls;
    unsigned int combine_calls;
    unsigned int record_calls;
    void *seen_user;
};

bool sample_probe(void *user, bool enabled, int32_t threshold, uint32_t period);
int32_t sample_combine(void *user, int32_t prefix, bool value);
void sample_record(void *user, uint32_t period, int32_t threshold, bool enabled);

#endif
