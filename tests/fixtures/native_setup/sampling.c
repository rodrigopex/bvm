#include "sampling.h"

#include <errno.h>

static bool should_fault_i32_eq(const struct sampling *state)
{
    return state != NULL && state->fault_i32_eq_call != 0u &&
           state->i32_eq_calls == state->fault_i32_eq_call;
}

int sampling_i32_eq_frame(struct bvm_native_stack *frame, void *user)
{
    struct sampling *const state = user;
    uint32_t right_bits;
    uint32_t left_bits;
    if (!bvm_native_pop(frame, &right_bits) || !bvm_native_pop(frame, &left_bits)) {
        return -1;
    }
    if (state != NULL) {
        ++state->i32_eq_calls;
        if (should_fault_i32_eq(state)) {
            return -1;
        }
    }
    return bvm_native_push(
        frame, bvm_cell_as_i32(left_bits) == bvm_cell_as_i32(right_bits) ? 1u : 0u)
        ? 1 : -1;
}

int32_t sampling_set_period(void *user, uint32_t period_ms)
{
    struct sampling *const state = user;
    if (state != NULL && state->calls < SAMPLING_TRACE_CAPACITY) {
        state->trace[state->calls] = 11u;
    }
    if (state != NULL) ++state->calls;
    if (state == NULL || period_ms == 0u || period_ms > 60000u) {
        return -ERANGE;
    }
    state->period_ms = period_ms;
    return 0;
}

int32_t sampling_set_threshold(void *user, int32_t threshold)
{
    struct sampling *const state = user;
    if (state != NULL && state->calls < SAMPLING_TRACE_CAPACITY) {
        state->trace[state->calls] = 12u;
    }
    if (state != NULL) ++state->calls;
    if (state == NULL || threshold < 0 || threshold > 100) {
        return -ERANGE;
    }
    state->threshold = threshold;
    state->threshold_configured = true;
    return 0;
}

int32_t sampling_start(void *user)
{
    struct sampling *const state = user;
    if (state != NULL && state->calls < SAMPLING_TRACE_CAPACITY) {
        state->trace[state->calls] = 13u;
    }
    if (state != NULL) ++state->calls;
    if (state == NULL || state->period_ms == 0u || !state->threshold_configured ||
        state->threshold < 0 ||
        state->threshold > 100) {
        return -EDOM;
    }
    state->started = true;
    return 0;
}

bool sampling_start_validation(void)
{
    struct sampling state = {0};
    if (sampling_start(&state) != -EDOM || state.calls != 1u ||
        state.threshold_configured || state.started) {
        return false;
    }
    if (sampling_set_period(&state, 1u) != 0 ||
        sampling_set_threshold(&state, 101) != -ERANGE ||
        state.threshold_configured) {
        return false;
    }
    if (sampling_start(&state) != -EDOM || state.started ||
        state.threshold_configured) {
        return false;
    }
    if (sampling_set_threshold(&state, 0) != 0 || !state.threshold_configured ||
        sampling_start(&state) != 0 || !state.started || state.threshold != 0) {
        return false;
    }
    return true;
}

bool sampling_fault_selector_validation(void)
{
    struct sampling state = {
        .i32_eq_calls = UINT32_MAX,
        .fault_i32_eq_call = 0u,
    };
    ++state.i32_eq_calls;
    if (state.i32_eq_calls != 0u || should_fault_i32_eq(&state)) {
        return false;
    }
    state.fault_i32_eq_call = 1u;
    ++state.i32_eq_calls;
    if (!should_fault_i32_eq(&state)) {
        return false;
    }
    state.fault_i32_eq_call = 0u;
    return !should_fault_i32_eq(&state);
}

static bool sampling_physical_set_period(struct sampling *state, uint8_t period)
{
    if (state == NULL) return false;
    state->period_ms = period;
    ++state->physical_calls;
    return true;
}

int32_t sampling_set_narrow_period(void *user, int32_t period)
{
    struct sampling *const state = user;
    if (state == NULL || period < 1 || period > UINT8_MAX) return -ERANGE;
    return sampling_physical_set_period(state, (uint8_t)period) ? 0 : -EINVAL;
}

bool sampling_probe(void *user, bool enabled, int32_t threshold, uint32_t period_ms)
{
    const struct sampling *const state = user;
    return state != NULL && enabled && state->threshold == threshold &&
           state->period_ms == period_ms;
}

void sampling_record(void *user, uint32_t period_ms, int32_t threshold, bool enabled)
{
    struct sampling *const state = user;
    if (state != NULL) {
        if (state->calls < SAMPLING_TRACE_CAPACITY) state->trace[state->calls] = 14u;
        ++state->calls;
        state->period_ms = period_ms;
        state->threshold = threshold;
        state->threshold_configured = true;
        state->started = enabled;
    }
}
