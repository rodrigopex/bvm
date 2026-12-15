# Environmental controller: C versus Lizp

This is a footprint benchmark for moving application policy from C into
Lizp. All three builds use the same simulated device,
26-tick input sequence, and output tracing. The C baseline does not link
BVM. Both Lizp builds link one BVM runtime and three behavior instances.
The default BVM build verifies packages on target. The opt-in trusted
embedded build checks emitted package bytes on the host and links only the
code slices, entry table, native calls, and instance storage. It cannot
admit a separately supplied `.bvmp`.

| Policy | What it does |
|---|---|
| [`fault`](fault.lizp) | Latches a failed sensor until it is healthy and an acknowledgement arrives. |
| [`climate`](climate.lizp) | Controls a fan with hysteresis and a restart lockout. Named entries switch its shared state between normal and low-power modes. A latched fault forces the simulated output off. |
| [`report`](report.lizp) | Emits the current status on a change or a simulated heartbeat. |

C owns the input sequence and invokes fault, climate, then reporting on
each tick. It sends the named climate entries when the mode changes.
Reports encode fan, fault, and low power as bits `1`, `2`, and `4`.
This is a simulation, not a safety policy for a physical device.

After any on-to-off transition, the fan cannot restart on the next two
ticks. The countdown advances even while a fault is latched; changing mode
or acknowledging a fault does not clear it. After the countdown reaches
zero, the fan can restart on the next tick if there is no latched fault
and the temperature meets the active turn-on threshold. The
[golden trace](../../../tests/zephyr/controller/compare.py) checks exact
threshold boundaries, a mode change during lockout in each direction,
and fault acknowledgements both before and after the lockout expires.

## Reproduce on `qemu_cortex_m3`

After [setting up the pinned Zephyr workspace](../../../README.md#set-up-the-zephyr-test-workspace),
run this from the repository root:

```sh
PYENV_VERSION=zephyr sh tests/zephyr/controller/benchmark.sh
```

The runner prints and saves `summary.txt` in a fresh
`build/controller-benchmark.*` directory each time. It keeps the three
ELFs, build logs, and ROM/RAM reports alongside the summary so you can
compare runs without overwriting the previous measurements. The runner
uses the active Zephyr toolchain; to reproduce the numbers below, select
Zephyr SDK 1.0.1 if you have multiple toolchains installed.

The comparison boots each image and checks every tick of the first and
steady-state passes against a golden trace. It compares the two sets of host
`.bvmp` artifacts byte for byte and checks that only the BVM ELFs link the
executor and only the target-verified ELF links the verifier and SHA-256.
It also prints the policy worker's observed stack use. The scenario returns
the policy state to its initial values before the second pass. Each pass
starts with a newly filled worker stack; logging and watermark inspection
run on the main thread after the worker has returned.

## Measured footprint

Zephyr v4.5.0, Zephyr SDK 1.0.1, `qemu_cortex_m3`, stock size optimization
without LTO:

| Measurement | C baseline | Trusted embedded | Target verified |
|---|---:|---:|---:|
| Whole firmware flash | 12,868 B | 14,644 B (+1,776 B) | 20,096 B (+7,228 B) |
| Whole firmware static RAM | 6,624 B | 6,688 B (+64 B) | 8,184 B (+1,560 B) |
| Policy worker stack used, first pass | 176 B | 240 B | 572 B |
| Policy worker stack used, steady pass | 176 B | 240 B | 344 B |

Whole-image sizes are from the linker memory-region summary; deltas are
relative to C. All builds
reserve the same 2,048 B worker stack, already included in static RAM.
The measured stack use is a watermark for this scenario, not a worst-case
stack guarantee or a hardware timing measurement.

`west ram_report` attributes the generated instance objects and buffers
as follows. Scratch is reserved per behavior even though verification is
only invoked on first use.

| Behavior | Target verified RAM | Of which verifier scratch | Trusted embedded RAM |
|---|---:|---:|---:|
| Fault | 250 B | 170 B | 16 B |
| Climate | 952 B | 836 B | 36 B |
| Report | 372 B | 280 B | 24 B |
| **Total** | **1,574 B** | **1,286 B** | **76 B** |

The generated objects total slightly more than the whole-image RAM
increase because the BVM policies replace the C policy globals and the
linker lays out the images differently. `west rom_report` attributes
5,177 B of flash to the target-verified BVM core and 1,934 B to its three
generated behaviors, including their native adapters. Trusted embedded
uses 676 B and 1,021 B, respectively.

Trusted embedded keeps the same Lizp declarations and analyzes the
serialized package on the host against the build's grants and provisioning.
That analysis shares the emitter's code-resource analysis; it is not a
second independent verifier. The target retains caller-context, busy,
bytecode bounds, and native frame count checks. It does not track native
effects or recheck native result scalar types at runtime. The firmware
build and linked image are the trust boundary.

## Matched `lua_zephyr` comparison

All four variants below use Picolibc, the same Zephyr SDK and board as
above, size optimization without LTO, and the same C device, scenario,
console trace, and 2,048 B policy worker stack. All four matched the
26-tick golden trace on both passes. The C and BVM variants were rebuilt
with Picolibc rather than comparing Lua against the Minimal libc builds above.

| Measurement | C baseline | Trusted embedded | Target verified | `lua_zephyr` |
|---|---:|---:|---:|---:|
| Whole firmware flash | 11,820 B | 13,596 B | 19,072 B | 60,896 B |
| Whole firmware static RAM | 6,648 B | 6,712 B | 8,216 B | 12,696 B |
| Policy worker stack used, first pass | 192 B | 256 B | 596 B | 768 B |
| Policy worker stack used, steady pass | 192 B | 256 B | 360 B | 588 B |

The [`lua_zephyr` build](https://github.com/zano-systems/lua_zephyr/tree/fef85a7ef3810525fd81ad310453112a652d54c9)
uses Lua 5.5.0 and stripped, precompiled bytecode. It calls the same three
policies in order through the same native device operations, using one Lua
state on the shared policy worker. It does not use the source parser,
standard libraries, Lua Zbus bindings, REPL, filesystem, or async scheduler.
The module still selects Zbus; its unused subscriber pool was set to one
buffer. The 3,840 B private Lua heap is included in static RAM. It was the
smallest tested heap that ran both passes without an allocation failure.
These are measurements of this firmware, not universal runtime minima.
The Lua harness is not part of the checked-in benchmark runner.
