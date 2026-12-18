# Trait-backed machine with scalar `std`

The trait selects the portable `std` catalog and the behavior imports it in
source. `(+ n 1)` uses checked `u32` addition because the trait's argument is
`u32`. The application declares no arithmetic wrappers.

From the repository root:

```sh
sample=samples/host/std
out=build/std
python3 -B tools/lizpc "$sample/machine.lizp" --emit vm \
  --trait "$sample/trait.lizp" --behavior-source "$sample/policy.lizp" \
  --declarations bvm.h --out-dir "$out"
python3 -B tools/lizpc "$sample/machine.lizp" --emit vm-access --out-dir "$out"
cc -std=c11 -Icore -Ilibraries/std -I"$out" \
  "$sample/main.c" "$out/bvm_machine_counter.c" \
  core/bvm.c core/bvm_package.c core/bvm_package_flow.c core/bvm_sha256.c \
  core/bvm_behavior.c core/bvm_vm.c -o "$out/std_sample"
"$out/std_sample"
```

It prints `42` and exits successfully only if the same machine also faults
on `UINT32_MAX + 1`. The generated machine needs `libraries/std` on its C
include path; standalone package compilation does not need C headers.
