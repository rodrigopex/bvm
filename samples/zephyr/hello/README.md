# BVM Hello World on Zephyr

[`hello.lizp`](hello.lizp) calls one C function to print `Hello, world!`.
The build runs `lizpc` to generate the behavior instance and embed its
bytecode in the firmware. [`main.c`](main.c) runs it with one call:

```c
bvm_exec_inst(&bvm_behavior_hello, BVM_CALL_THREAD);
```

The build initializes the instance's storage. The application does not
assemble a native table, allocate a VM stack, or call the verifier itself.
This sample explicitly enables trusted embedded mode in its own `prj.conf`.
The compiler validates the emitted package on the host and links the selected
code and native bindings directly; the firmware omits the package verifier.
This mode is appropriate here because the behavior is built into this firmware,
not supplied separately at runtime. Its used native imports are authorized by
the trusted declarations in `hello.lizp`; no `--grant` list or explicit native
IDs are needed. Each declaration must still specify `:effects` and `:binding`.
Zephyr queues the native's `printk()` output through deferred logging so the
behavior does not wait for the UART.

After [setting up the pinned workspace](../../../README.md#set-up-the-zephyr-test-workspace),
run from its `ws/` directory:

```sh
PYENV_VERSION=zephyr west build -b qemu_cortex_m3 \
  -d ../build/zephyr-hello -p always ../samples/zephyr/hello
PYENV_VERSION=zephyr west build -d ../build/zephyr-hello -t run
```

Expect `Hello, world!` on the console. Quit QEMU with `Ctrl+A`, then `X`.
Next: the [calculator](../calculator/README.md) uses the same call to run
a behavior that calls several C arithmetic functions.
