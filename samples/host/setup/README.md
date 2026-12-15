# Configure a C value from Lizp

[`setup.lizp`](setup.lizp) sets one sampling period. `lizpc` generates the
embedded package and instance. [`main.c`](main.c) supplies one ordinary C
function and calls `bvm_exec_inst()`; BVM verifies and initializes the
instance on first use. This sample only stores a configuration value. It
does not start a timer or read a sensor.

From the repository root:

```sh
cmake -S . -B build/host
cmake --build build/host --target bvm_setup_sample
./build/host/bvm_setup_sample
```

Expected output: `Sampling period: 1000 ms`.

The interface ID `1` is an arbitrary identifier for this example. The build
grants native ID `1` explicitly. The larger setup and fault-handling fixture
is under [`tests/fixtures/native_setup/`](../../../tests/fixtures/native_setup/).
