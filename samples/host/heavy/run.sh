#!/bin/sh
set -eu

sample_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH= cd -- "$sample_dir/../../.." && pwd)
build=$(mktemp -d "${TMPDIR:-/tmp}/bvm-heavy.XXXXXX")
trap 'rm -rf -- "$build"' EXIT

python=${PYTHON:-python3}
compiler=${CC:-cc}

build_and_run() {
    mode=$1
    shift
    output=$build/$mode

    "$python" -B "$repo/tools/lizpc" "$sample_dir/heavy.lizp" \
        --declarations heavy_native.h --embedded-instance bvm_behavior_heavy \
        --out-dir "$output" "$@"

    set --
    if [ "$mode" = trusted ]; then
        set -- -DBVM_TRUSTED_EMBEDDED
    else
        set -- "$repo/core/bvm_package.c" "$repo/core/bvm_package_flow.c" \
            "$repo/core/bvm_sha256.c"
    fi

    "$compiler" -std=c11 -O2 -Wall -Wextra -Wpedantic -Wconversion \
        -Wsign-conversion -Werror -I"$repo/core" -I"$sample_dir" -I"$output" \
        "$sample_dir/main.c" "$sample_dir/heavy_native.c" "$output/bvm_manifest.c" \
        "$repo/core/bvm.c" "$repo/core/bvm_behavior.c" "$@" -o "$output/run"
    "$output/run" > "$output/trace.txt"
}

build_and_run verified --grant 1 --grant 2 --grant 3 --grant 4 --grant 5 --grant 6 --grant 7
build_and_run trusted --trusted-embedded
cmp "$build/verified/package.bvmp" "$build/trusted/package.bvmp"
cmp "$build/verified/trace.txt" "$build/trusted/trace.txt"
cat "$build/verified/trace.txt"
cat "$build/verified/resources.json"
