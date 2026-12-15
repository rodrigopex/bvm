#include "device.h"
#include "policy.h"

#include <stddef.h>

static bool low_power;
static bool fault_latched;
static bool fan;
static uint32_t last_report;

bool policy_set_low_power(bool enabled)
{
    low_power = enabled;
    return true;
}

bool policy_tick(void)
{
    if (device_sensor_failed(NULL)) {
        fault_latched = true;
    } else if (device_acknowledge(NULL)) {
        fault_latched = false;
    }
    device_set_fault(NULL, fault_latched);

    if (device_fault(NULL)) {
        fan = false;
    } else {
        const int32_t temperature = device_temperature(NULL);
        fan = fan ? temperature > (low_power ? 30 : 26)
                  : temperature >= (low_power ? 35 : 30);
    }
    device_set_fan(NULL, fan);

    const uint32_t status = device_status(NULL);
    if (status != last_report || device_heartbeat(NULL)) {
        last_report = status;
        device_report(NULL, status);
    }
    return true;
}
