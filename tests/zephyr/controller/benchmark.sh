#!/bin/sh
# Build and compare all controller variants in a fresh output directory.
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
if [ ! -f "$root/ws/.west/config" ]; then
    printf '%s\n' "Set up the pinned Zephyr workspace first: sh zephyr-test/setup.sh" >&2
    exit 1
fi
mkdir -p "$root/build"
output=$(mktemp -d "$root/build/controller-benchmark.XXXXXX")
printf 'Benchmark output: %s\n' "$output"
cd "$root/ws"

capture()
{
    log=$1
    shift
    if ! "$@" >"$log" 2>&1; then
        cat "$log" >&2
        exit 1
    fi
}

for variant in c trusted verified; do
    case "$variant" in
        c) set -- -DCONTROLLER_BVM=OFF ;;
        trusted) set -- -DCONTROLLER_BVM=ON -DEXTRA_CONF_FILE=trusted.conf ;;
        verified) set -- -DCONTROLLER_BVM=ON ;;
    esac
    build="$output/$variant"
    capture "$output/$variant.build.log" west build -b qemu_cortex_m3 \
        -d "$build" "$root/samples/zephyr/controller" -- "$@"
    for report in rom ram; do
        capture "$output/$variant.$report.log" west build -d "$build" -t "${report}_report"
    done
done

capture "$output/comparison.log" python3 -B "$root/tests/zephyr/controller/compare.py" \
    "$output/c" "$output/verified" --trusted-build "$output/trusted"
{
    for variant in c trusted verified; do
        printf '\n%s\n' "$variant"
        grep -E '^[[:space:]]*(FLASH|RAM):' "$output/$variant.build.log"
    done
    printf '\n'
    cat "$output/comparison.log"
} >"$output/summary.txt"
cat "$output/summary.txt"
