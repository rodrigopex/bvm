# Resumable heavy workload in Lizp

This host sample adapts the numeric workload in Zano's
[Lua Zephyr heavy sample](https://github.com/zano-systems/lua_zephyr/blob/fef85a7ef3810525fd81ad310453112a652d54c9/samples/heavy/src/heavy.lua).
It exercises shared state across entries, typed private functions, bounded
`dotimes` expansion, checked arithmetic, and native result publication.

[`heavy.lizp`](heavy.lizp) processes ten items per active call to its default
entry. Each job takes five ticks to accumulate 50 polynomial terms and 20 ticks
to reduce 200 weighted values. The caller can pause, resume, or reset between
ticks. Progress lives in the Lizp instance. The C runner schedules the calls
and validates each result.

The original Lua script creates functions at runtime, recurses, builds a
string, and fills a table before reducing it. This sample uses the closed
form of the fixed recursive term, tracks an ASCII checksum as characters
are produced, and folds weighted values as they are generated. Job zero
matches the original numeric result, `838332356`. Jobs 1–9 add their job
index to the score so both parity branches are exercised. Each job also emits
the ASCII checksum `3875`. This is an adaptation, not a direct benchmark of
the upstream Lua workload.

## Run on a host

With Python 3.10+ and a C11 compiler such as Clang or GCC, run from the
repository root:

```sh
sh samples/host/heavy/run.sh
```

The runner builds and executes both the verified-package and trusted embedded
variants on the host. It checks byte-identical packages and traces, publication
on the exact completion tick, pause/resume mid-job, reset during a paused partial
job, and reset after all ten jobs finish. Build artifacts are temporary. Set
`PYTHON` or `CC` to select the interpreter or compiler.

## Compiler resource report

| Resource | Value |
|---|---:|
| Serialized package | 2,811 B |
| Operand stack peak | 3 cells |
| Data storage | 38 cells, including 8 persistent and 30 private |
| Default entry maximum path | 397 VM instructions |
| Verifier scratch | 9,684 B |

The compiler unrolls the ten-item `dotimes` bodies. Each active tick advances
one phase only. The fuel count bounds VM instructions, not work inside the
C bindings. Verifier scratch is generated provisioning for the verified
variant. Trusted embedded checks the package at build time and omits that
buffer. These figures are compiler resource counts, not whole-firmware
flash or RAM measurements.
