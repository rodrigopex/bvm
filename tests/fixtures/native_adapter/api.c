#include "api.h"

bool sample_probe(void *user, bool enabled, int32_t threshold, uint32_t period)
{
    struct adapter_observation *const observation = user;
    observation->probe_enabled = enabled;
    observation->probe_threshold = threshold;
    observation->probe_period = period;
    observation->seen_user = user;
    ++observation->probe_calls;
    return enabled && threshold == INT32_MIN && period == UINT32_MAX;
}

int32_t sample_combine(void *user, int32_t prefix, bool value)
{
    struct adapter_observation *const observation = user;
    observation->combine_prefix = prefix;
    observation->combine_flag = value;
    observation->seen_user = user;
    ++observation->combine_calls;
    return prefix + (value ? 10 : 0);
}

void sample_record(void *user, uint32_t period, int32_t threshold, bool enabled)
{
    struct adapter_observation *const observation = user;
    observation->record_period = period;
    observation->record_threshold = threshold;
    observation->record_enabled = enabled;
    observation->seen_user = user;
    ++observation->record_calls;
}
