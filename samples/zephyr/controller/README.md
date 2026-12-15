# Environmental controller: C versus Lizp

This is a footprint benchmark for moving application policy from C into
Lizp. All three builds use the same simulated device,
13-tick input sequence, and output tracing. The C baseline does not link
BVM. Both Lizp builds link one BVM runtime and three behavior instances.
The default BVM build verifies packages on target. The opt-in trusted
embedded build checks emitted package bytes on the host and links only the
code slices, entry table, native calls, and instance storage. It cannot
admit a separately supplied `.bvmp`.

| Policy | What it does |
|---|---|
| [`fault`](fault.lizp) | Latches a failed sensor until it is healthy and an acknowledgement arrives. |
| [`climate`](climate.lizp) | Controls a fan with hysteresis. Named entries switch its shared state between normal and low-power modes. A latched fault forces the simulated output off. |
| [`report`](report.lizp) | Emits the current status on a change or a simulated heartbeat. |

C owns the input sequence and invokes fault, climate, then reporting on
each tick. It sends the named climate entries when the mode changes.
Reports encode fan, fault, and low power as bits `1`, `2`, and `4`.
This is a simulation, not a safety policy for a physical device.

## Reproduce on `qemu_cortex_m3`

From the [pinned Zephyr workspace](../../../README.md#set-up-the-zephyr-test-workspace)
`ws/` directory, build all three variants:

```sh
PYENV_VERSION=zephyr west build -b qemu_cortex_m3 \
  -d ../build/zephyr-controller-c ../samples/zephyr/controller \
  -- -DCONTROLLER_BVM=OFF
PYENV_VERSION=zephyr west build -b qemu_cortex_m3 \
  -d ../build/zephyr-controller-verified ../samples/zephyr/controller \
  -- -DCONTROLLER_BVM=ON
PYENV_VERSION=zephyr west build -b qemu_cortex_m3 \
  -d ../build/zephyr-controller-trusted ../samples/zephyr/controller \
  -- -DCONTROLLER_BVM=ON -DEXTRA_CONF_FILE=trusted.conf

for variant in c verified trusted; do
  PYENV_VERSION=zephyr west build -d "../build/zephyr-controller-$variant" -t rom_report
  PYENV_VERSION=zephyr west build -d "../build/zephyr-controller-$variant" -t ram_report
done

python3 -B ../tests/zephyr/controller/compare.py \
  ../build/zephyr-controller-c ../build/zephyr-controller-verified \
  --trusted-build ../build/zephyr-controller-trusted
```

The comparison boots each image and checks every tick of the first and
steady-state passes against a golden trace. It compares the two sets of host
`.bvmp` artifacts byte for byte and checks that the trusted ELF has no
package verifier, SHA, or raw execution symbols. It also prints the policy
worker's observed stack use. The scenario returns the policy state to its
initial values before the second pass. Each pass starts with a newly filled
worker stack; logging and watermark inspection run on the main thread
after the worker has returned.

## Measured footprint

Zephyr v4.5.0, Zephyr SDK 1.0.1, `qemu_cortex_m3`:

| Measurement | C baseline | Target verified | Trusted embedded |
|---|---:|---:|---:|
| Whole firmware flash | 12,724 B | 19,720 B | 14,340 B |
| Whole firmware static RAM | 6,512 B | 7,600 B | 6,576 B |
| Policy worker stack used, first pass | 176 B | 572 B | 240 B |
| Policy worker stack used, steady pass | 176 B | 344 B | 240 B |

Whole-image sizes are from the linker memory-region summary. All builds
reserve the same 2,048 B worker stack, already included in static RAM.
The measured stack use is a watermark for this scenario, not a worst-case
stack guarantee or a hardware timing measurement.

`west ram_report` attributes the generated instance objects and buffers
as follows. Scratch is reserved per behavior even though verification is
only invoked on first use.

| Behavior | Target verified RAM | Of which verifier scratch | Trusted embedded RAM |
|---|---:|---:|---:|
| Fault | 250 B | 170 B | 16 B |
| Climate | 472 B | 372 B | 28 B |
| Report | 372 B | 280 B | 24 B |
| **Total** | **1,094 B** | **822 B** | **68 B** |

The generated objects total slightly more than the whole-image RAM
increase because the BVM policies replace the C policy globals and the
linker lays out the images differently. `west rom_report` attributes
5,177 B of flash to the target-verified BVM core and 1,712 B to its three
generated behaviors, including their native adapters. Trusted embedded
uses 676 B and 867 B, respectively.

Trusted embedded keeps the same Lizp declarations and analyzes the
serialized package on the host against the build's grants and provisioning.
That analysis shares the emitter's code-resource analysis; it is not a
second independent verifier. The target retains caller-context, busy,
bytecode bounds, and native frame count checks. It does not track native
effects or recheck native result scalar types at runtime. The firmware
build and linked image are the trust boundary.
