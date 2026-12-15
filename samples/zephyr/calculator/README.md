# BVM calculator on Zephyr

[`calculator.lizp`](calculator.lizp) has one default entry: it computes and
prints all five results in order. [`main.c`](main.c) supplies the C natives
and calls `bvm_exec_inst(&bvm_behavior_calculator, BVM_CALL_THREAD)`. The compiler
generates the behavior instance and its two-cell operand stack (8 bytes).
The build initializes the instance's storage. This sample explicitly enables
trusted embedded mode in its own `prj.conf`: the compiler validates the emitted
package on the host and links its code and native bindings directly, so the
firmware omits the package verifier. This is suitable for this build-time
behavior, not separately supplied runtime behavior. Used native imports are
authorized by the trusted declarations in `calculator.lizp`; no `--grant` list
or explicit native IDs are needed. Declarations still specify `:effects` and
`:binding`.

The `defnative` declarations connect Lizp names to C functions. For example,
`calc.add` calls `native_add` with two signed 32-bit operands and one result.
The VM pushes `7` and `3`, calls the wrapper, and passes `10` to `console.print`,
which the behavior calls as `print` after `(use console)`.
As in Hello World, Zephyr defers console output so the native does not wait
for the UART.

## Run on Zephyr

From the [pinned workspace](../../../README.md#set-up-the-zephyr-test-workspace)
`ws/` directory (CMake compiles Lizp automatically):

```sh
PYENV_VERSION=zephyr west build -b qemu_cortex_m3 \
  -d ../build/zephyr-calculator ../samples/zephyr/calculator
PYENV_VERSION=zephyr west build -d ../build/zephyr-calculator -t run
```

After boot, the console prints `10`, `4`, `21`, `2`, and `-7`, one value per
line. The C wrappers use GCC/Clang overflow builtins with `i32` results,
without widening to 64-bit C values. Division truncates toward zero and
checks both zero divisors and `INT32_MIN / -1`. On overflow or division by
zero, the native faults and `bvm_exec_inst()` stops at that operation. Quit
QEMU with `Ctrl+A`, then `X`.
