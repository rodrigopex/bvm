# LIZP — Lifecycle Integration for Zephyr Products

**Configure the product. Provision each device. Program its behavior.**

With LIZP, you write application policies in **Lizp**, a small Lisp-inspired
language, and run them on **BVM** (Behavior Virtual Machine). Drivers,
device operations, and scheduling stay in C.

Consider a manufacturer shipping thousands of temperature controllers with
the same firmware. LIZP separates the configuration they share, the data
unique to each device, and the rules that govern the fan at runtime.

| Lifecycle stage | Temperature controller example | Support today |
|---|---|---|
| **Configuration** | Choose features, bind C functions, and set memory limits at build time. | `lizpc` generates fixed-capacity machines. [Static feature configuration](STATIC_CONFIGURATION.md) is deferred. |
| **Provisioning** | Assign each unit a serial number, credentials, and sensor calibration during manufacturing or commissioning. | A project goal, not yet implemented. |
| **Behavior** | Decide when to run the fan and how to respond to a fault. | Firmware runs embedded behaviors. Replacement has been demonstrated on the host only. |

## Static firmware. Dynamic behavior.

The `lizpc` host compiler turns `.lizp` source into bytecode and generates
C code for the firmware build. BVM runs the bytecode with fixed storage
and no heap or on-device compiler. The portable C core does not depend on
Zephyr or Lizp.

The proposed [feature configuration backend](PROJECT.md#114-generated-c-macros)
would complement Zephyr's Devicetree and Kconfig. At build time, `lizpc`
would turn software feature declarations into C macros in `lizp_generated.h`.
Using those macros would not require BVM or a runtime configuration parser.

## Example: one fan policy, three entry points

In the simulated [environmental controller](samples/zephyr/controller/README.md),
C supplies the temperature and fault status, sets the fan output, and decides
when each entry runs. Lizp decides when the fan should run:

- **Default entry:** Once per tick, turn the fan off on a fault. Otherwise,
  use different start and stop temperatures so the fan doesn't toggle around
  one threshold. After a stop, prevent a restart for the next two ticks.
- **`low-power` and `normal-power`:** Switch temperature thresholds without
  resetting the fan state or canceling an active restart delay.

This is the behavior from [`climate.lizp`](samples/zephyr/controller/climate.lizp);
the interface and typed C binding declarations are omitted here.

```lisp
(import device)
(behavior climate
  (defvar reduced-power nil :type bool)
  (defvar fan nil :type bool)
  (defvar restart-delay 0 :type u32)
  (defentry-default ()
    (let ((locked (/= restart-delay 0)))
      (let ((next-fan
              (if (device.fault) nil
                (if fan
                    (> (device.temperature) (if reduced-power 30 26))
                    (and (not locked)
                         (>= (device.temperature) (if reduced-power 35 30)))))))
        (setf restart-delay
          (if (and fan (not next-fan)) 2
            (if locked (- restart-delay 1) 0)))
        (setf fan next-fan)
        (device.set-fan fan))))
  (defentry low-power () :returns void
    (setf reduced-power t))
  (defentry normal-power () :returns void
    (setf reduced-power nil)))
```

[The C caller](samples/zephyr/controller/policy_bvm.c) uses `bvm_exec_inst()`
for the default entry and `bvm_exec_inst_entry()` with a generated selector
when the power mode changes. All three entries share the same instance state.
You can change the thresholds or restart delay in Lizp and rebuild without
changing the C device code or scheduling.

## Execution and deployment

Each invocation runs synchronously in the caller's context. BVM starts no
threads and allows only one active invocation per instance. It calls only
explicitly bound C functions. Fixed VM storage and bounded bytecode execution
do not guarantee the timing of those functions.

Behaviors currently ship inside the firmware. **Target verification** is the
default: the device independently checks the embedded package before first
execution. **Trusted embedded** is opt-in: the build checks the package on the
host and links the bytecode and bindings directly, without the target package
verifier. Use it only for behaviors you trust as part of the firmware image.
Typed Zbus events and on-device runtime replacement, including bytecode-only
OTA updates, are [planned](PLAN.md). The host replacement proof is described
below.

## Controller footprint benchmark

The [environmental controller benchmark](samples/zephyr/controller/README.md)
runs three policies: a sensor fault latch, fan control with hysteresis and
restart lockout, and status reporting. The C baseline, both BVM builds, and
`lua_zephyr` all matched the same 26-tick golden trace on the first and
steady-state passes.

Recorded results on Zephyr v4.5.0 with Zephyr SDK 1.0.1, `qemu_cortex_m3`,
Picolibc, and size optimization without LTO:

| Measurement | C only | BVM trusted embedded | BVM target verified | `lua_zephyr` |
|---|---:|---:|---:|---:|
| Whole firmware flash | 11,820 B | 13,596 B | 19,072 B | 60,896 B |
| Whole firmware static RAM | 6,648 B | 6,712 B | 8,216 B | 12,696 B |
| Policy worker stack used, first pass | 192 B | 256 B | 596 B | 768 B |
| Policy worker stack used, steady pass | 192 B | 256 B | 360 B | 588 B |

For this workload, trusted embedded adds **1,776 B of flash and 64 B of
static RAM** over C. The Lua build uses precompiled bytecode and includes a
3,840 B Lua heap in static RAM. All builds reserve the same 2,048 B worker
stack, already counted in static RAM. The stack figures are observed
watermarks, not worst-case bounds. This is an emulator footprint comparison,
not a hardware timing benchmark.

The [checked-in runner](samples/zephyr/controller/README.md#reproduce-on-qemu_cortex_m3)
reproduces the C and BVM comparison with Minimal libc. The
[matched Picolibc comparison](samples/zephyr/controller/README.md#matched-lua_zephyr-comparison)
above is recorded separately; the Lua harness is not included in that runner.

## Phase 7A: Same console, different cartridges

Think of the VM as a game console and a compiled Lizp behavior (`.bvmp`)
as a cartridge. Swapping cartridges changes what the console does, not
how the controller connects or what hardware the console has. Likewise,
a replacement behavior can change the policy without changing the VM's
input and result types, native bindings, or memory limits.

```mermaid
flowchart TD
    A["Cartridge A: behavior package"]
    B["Cartridge B: replacement package"]
    C["Application C: push, run, pop"]
    subgraph Console["Console: fixed firmware VM"]
        V["Verify candidate against the machine contract"]
        P["One active behavior"]
        R["Fixed input, results, natives, and memory limits"]
        R --> V
        V -->|"If compatible and idle"| P
    end
    A --> V
    B --> V
    C --> R
    R -->|"Run"| P
```

A reloadable VM starts empty or preloaded. It verifies a candidate before
swapping it in, and a rejected candidate leaves the existing behavior and
state intact. A successful swap starts the new behavior from its declared
initial state. An explicitly sealed VM does not accept replacements.

This is the [Phase 7A host milestone](PLAN.md#phase-7--verified-runtime-replacement-and-bytecode-only-ota),
not an OTA feature. It proves the fixed contract and idle replacement on
the host. The [current design](spec/single-entry-input-proposal.md) describes
how Lizp `(vm …)` declares the machine separately from the behavior it runs.
The [portable behavior host proof](frontends/lizp/README.md#end-to-end-host-portability-proof-portability-checkpoint-4)
compiles a named behavior against a shared `vm-trait`, then loads identical
package bytes on two generated machines with different capacities.
On-device bytecode updates, authentication, and power-loss handling remain
Phase 7B work.

## Build and run on a host

With CMake 3.20+, a C11 compiler and Python 3.10+:

```sh
cmake -S . -B build/host -DCMAKE_BUILD_TYPE=Release
cmake --build build/host
ctest --test-dir build/host --output-on-failure
./build/host/bvm_setup_sample
```

The sample prints `Sampling period: 1000 ms`.
Use `-DBVM_SANITIZERS=ON` in a separate CMake build directory for ASan/UBSan
with GCC or Clang. Use `-DBUILD_TESTING=OFF` to build just the C library, with
no Python dependency.

The [heavy host sample](samples/host/heavy/README.md) runs a resumable numeric
workload in both verified-package and trusted embedded modes.

For an assembler round trip using a trusted test fixture:

```sh
python3 tools/bvm_asm.py assemble tests/fixtures/counter.asm build/host/counter.bvm
python3 tools/bvm_asm.py disassemble build/host/counter.bvm build/host/counter.roundtrip.asm
python3 tools/bvm_asm.py assemble build/host/counter.roundtrip.asm build/host/counter.roundtrip.bvm
cmp build/host/counter.bvm build/host/counter.roundtrip.bvm
```

## Set up the Zephyr test workspace

For your first BVM firmware build, follow the
[Hello World sample](samples/zephyr/hello/README.md) after setting up the
workspace below. The [Lizp calculator](samples/zephyr/calculator/README.md)
uses the same execution API to call several native arithmetic functions.

With Git and `west` available in the `zephyr` pyenv environment, run:

```sh
sh zephyr-test/setup.sh
```

This creates the ignored `ws/` directory from the tracked
[`zephyr-test/west.yml`](zephyr-test/west.yml). It fetches only Zephyr v4.5.0
and the `cmsis_6` revision selected by that release. Both checkouts must
have depth one. The script ignores any inherited `ZEPHYR_BASE`, but this
repository must not sit inside another west workspace. A failed `west init`
is cleaned up so it can be retried. An existing workspace, including one
left by a failed fetch, is not overwritten; move it aside before
reconstructing it.

The bootstrap does not install Python packages or an SDK. A Cortex-M3
smoke build needs the Zephyr build requirements in the `zephyr` environment
and a compatible ARM toolchain. Running tests additionally needs QEMU.
With those prerequisites, from `ws/`:

```sh
PYENV_VERSION=zephyr west build -b qemu_cortex_m3 zephyr/samples/hello_world -p auto -- -DCONFIG_MINIMAL_LIBC=y
```

This verifies the Zephyr workspace, not the BVM runtime. Follow the
[BVM Ztest app instructions](tests/zephyr/setup/README.md) to reproduce
the verified scalar setup proof in QEMU. The host workflow remains available.
To check the bootstrap without downloading Zephyr, run
`PYENV_VERSION=zephyr python3 -B zephyr-test/test_setup.py` from the project root.

## Editor support

The [Zed extension](editors/zed/README.md) highlights `.lizp` files and runs
the in-tree language server, `tools/lizp-lsp`. The server reports syntax
errors as you type. On save it reports the compiler's diagnostics, using the
same inputs and options as the Zephyr build, which records them in
`build/lizp_commands.json`.

## Further reading

- [Architecture](PROJECT.md) and [roadmap](PLAN.md), including validation records.
- [Lizp compiler](frontends/lizp/README.md), [package v1 verifier contract](spec/package-v1.md),
  and [ISA v0](spec/isa-v0.md). The raw interpreter entry point is for trusted
  test fixtures only; see the [host proof](tests/host_proof/README.md) for
  lower-level execution and admission tests.
- [Archived Lizp macro prototype](lizp-macro-experiment/README.md), which
  expands syntax but does not emit BVM bytecode.
- [Contributing](CONTRIBUTING.md) for commit and release conventions.
