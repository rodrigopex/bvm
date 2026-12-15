# bvm
Behavior Virtual Machine for embedded systems

Write a behavior in Lizp, let `lizpc` generate a C instance, and run it
with `bvm_exec_inst(instance, context)`. Target-verified builds verify and
initialize the instance on first use. Trusted embedded builds check and
provision it during the firmware build instead.

Start with [BVM Hello World on Zephyr](samples/zephyr/hello/README.md), then
try the [Lizp calculator](samples/zephyr/calculator/README.md). Both use the
same API in trusted embedded mode on `qemu_cortex_m3`.
The [Zephyr counters sample](samples/zephyr/counters/README.md) compares
shared state across two entries with separate behavior instances, including
their measured RAM costs.
The [controller benchmark](samples/zephyr/controller/README.md) compares
three Lizp policies with a C-only implementation of the same scenario.
The [host setup sample](samples/host/setup/README.md) shows one native
configuration call through a generated BVM instance.
The [heavy host sample](samples/host/heavy/README.md) runs a resumable numeric
workload in both verified-package and trusted embedded modes.

For internals, see the [scalar Lizp frontend](frontends/lizp/README.md),
[package v1 verifier contract](spec/package-v1.md), and
[ISA v0](spec/isa-v0.md). The raw interpreter entry point is for trusted
test fixtures only. The [host proof](tests/host_proof/README.md) and
[scalar setup Ztest](tests/zephyr/setup/README.md) cover lower-level entry
invocation and verification separately.
The separate [Lizp macro prototype](lizp-macro-experiment/README.md) produces
canonical core syntax; it does not yet emit BVM bytecode.

See [Contributing](CONTRIBUTING.md) for commit and release conventions.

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

For an assembler round trip using a trusted test fixture:

```sh
python3 tools/bvm_asm.py assemble tests/fixtures/counter.asm build/host/counter.bvm
python3 tools/bvm_asm.py disassemble build/host/counter.bvm build/host/counter.roundtrip.asm
python3 tools/bvm_asm.py assemble build/host/counter.roundtrip.asm build/host/counter.roundtrip.bvm
cmp build/host/counter.bvm build/host/counter.roundtrip.bvm
```

## Set up the Zephyr test workspace

With Git and `west` available in the `zephyr` pyenv environment, run:

```sh
sh zephyr-test/setup.sh
```

This creates the ignored `ws/` directory from the tracked
[`zephyr-test/west.yml`](zephyr-test/west.yml). It fetches only Zephyr v4.5.0
and the `cmsis_6` revision selected by that release. Both checkouts must
have depth one. The script ignores any inherited `ZEPHYR_BASE`, but BVM must
not sit inside another west workspace. A failed `west init` is cleaned up so
it can be retried. An existing workspace, including one left by a failed
fetch, is not overwritten; move it aside before reconstructing it.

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

See [PLAN.md](PLAN.md) for milestone gates and validation records.
