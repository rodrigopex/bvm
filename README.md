# bvm
Behavior Virtual Machine for embedded systems

The portable C11 VM and Python assembler implement [ISA v0](spec/isa-v0.md)
for **trusted host fixtures only**. There is no deployment verifier yet.
The separate [Lizp macro prototype](lizp-macro-experiment/README.md) produces
canonical core syntax; it does not yet emit BVM bytecode.

## Build and run on a host

With CMake 3.20+, a C11 compiler and Python 3.10+:

```sh
cmake -S . -B build/host -DCMAKE_BUILD_TYPE=Release
cmake --build build/host
ctest --test-dir build/host --output-on-failure
./build/host/bvm_counter
```

The sample embeds bytecode generated from `samples/host/counter.asm`. It
increments a persistent counter in each of two independent VM instances and
reports whether the count reached three. It takes no external bytecode input.
Use `-DBVM_SANITIZERS=ON` in a separate CMake build directory for ASan/UBSan
with GCC or Clang. Use `-DBUILD_TESTING=OFF` to build just the C library, with
no Python dependency.

For a raw bytecode round trip:

```sh
python3 tools/bvm_asm.py assemble samples/host/counter.asm build/host/counter.bvm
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

This verifies the Zephyr workspace, not the BVM runtime. The BVM Ztest
adapter is a separate step; the host test workflow above remains available.
To check the bootstrap without downloading Zephyr, run
`PYENV_VERSION=zephyr python3 -B zephyr-test/test_setup.py` from the project root.

See [PLAN.md](PLAN.md) for milestone gates and validation records.
