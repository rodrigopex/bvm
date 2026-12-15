#!/usr/bin/env python3
"""Boot controller variants and check the same golden trace and build boundary."""

import argparse
import os
from pathlib import Path
import re
import selectors
import subprocess
import time


# (fan on, fault latched, report status or -1 if no report)
EXPECTED = [
    (0, 0, 0),   # Startup heartbeat.
    (0, 0, -1),  # Below the normal turn-on threshold.
    (1, 0, 1),   # At the normal turn-on threshold.
    (1, 0, -1),  # Hysteresis keeps the fan on.
    (0, 0, 0),   # At the normal turn-off threshold.
    (0, 0, 4),   # First blocked tick; entering low power does not reset the delay.
    (0, 0, -1),  # Second blocked tick, even at the low-power turn-on threshold.
    (0, 0, -1),  # Delay expired, but temperature is below the new threshold.
    (1, 0, 5),   # At the low-power turn-on threshold.
    (1, 0, -1),  # Low-power hysteresis keeps the fan on.
    (0, 1, 6),   # Sensor failure overrides the fan.
    (0, 1, -1),  # Acknowledgement while failed does not clear the latch.
    (0, 1, -1),  # Sensor recovery without acknowledgement does not clear it either.
    (1, 0, 5),   # Acknowledge after the lockout already elapsed during the fault.
    (0, 1, 6),   # A second fault forces the fan off and starts a fresh lockout.
    (0, 0, 4),   # Early acknowledgement clears fault but not the restart delay.
    (0, 0, -1),  # Still blocked for the second tick.
    (1, 0, 5),   # Restart on the first eligible tick.
    (1, 0, 5),   # Heartbeat reports unchanged status.
    (0, 0, 4),   # At the low-power turn-off threshold.
    (0, 0, 0),   # Returning to normal also preserves the restart delay.
    (0, 0, -1),  # Second blocked tick at the normal turn-on threshold.
    (1, 0, 1),   # Restart on expiry, at the same temperature.
    (0, 0, 0),   # Shut off again.
    (0, 0, -1),  # Let the delay expire before replaying the scenario.
    (0, 0, -1),
]
STACK = re.compile(r"STACK (first|steady) (\d+)/(\d+)")
TRACE = re.compile(r"TRACE (first|steady) (\d+) ([01]) ([01]) (-1|[0-7])")


def build_tool(build: Path, variable: str) -> str:
    cache = (build / "CMakeCache.txt").read_text(encoding="utf-8")
    tool = re.search(rf"^{variable}:FILEPATH=(.+)$", cache, re.MULTILINE)
    if tool is None:
        raise ValueError(f"{variable} not found in {build}/CMakeCache.txt")
    return tool.group(1)


def read_console(build: Path) -> list[str]:
    command = [
        build_tool(build, "QEMU"), "-cpu", "cortex-m3", "-machine", "lm3s6965evb",
        "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-no-reboot", "-net", "none", "-kernel", str(build / "zephyr/zephyr.elf"),
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        assert proc.stdout is not None
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            output = bytearray()
            deadline = time.monotonic() + 20
            try:
                while time.monotonic() < deadline:
                    if not selector.select(max(0, deadline - time.monotonic())):
                        break
                    chunk = os.read(proc.stdout.fileno(), 4096)
                    if not chunk:
                        break
                    output.extend(chunk)
                    if any(marker in output for marker in
                           (b"CONTROLLER DONE", b"CONTROLLER FAILED", b"ZEPHYR FATAL")):
                        break
            finally:
                if proc.poll() is None:
                    proc.kill()
    lines = output.decode(errors="replace").splitlines()
    if ("CONTROLLER DONE" not in lines or "CONTROLLER FAILED" in lines
            or b"ZEPHYR FATAL" in output):
        raise ValueError(f"{build}: incomplete or failed run:\n" + "\n".join(lines))
    return lines


def check(build: Path) -> dict[str, tuple[int, int]]:
    traces: dict[str, list[tuple[int, ...]]] = {"first": [], "steady": []}
    stacks: dict[str, tuple[int, int]] = {}
    for line in read_console(build):
        if match := STACK.fullmatch(line):
            label, used, capacity = match.groups()
            if label in stacks or not 0 < int(used) < int(capacity):
                raise ValueError(f"{build}: invalid stack report: {line}")
            stacks[label] = (int(used), int(capacity))
        elif match := TRACE.fullmatch(line):
            label, *fields = match.groups()
            traces[label].append(tuple(map(int, fields)))

    expected = [(tick, *row) for tick, row in enumerate(EXPECTED)]
    for label, trace in traces.items():
        if trace != expected or label not in stacks:
            raise ValueError(f"{build}: {label} trace or stack report mismatch:\n"
                             f"expected {expected}\nactual   {trace}\nstacks   {stacks}")
    return stacks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("c_build", type=Path)
    parser.add_argument("bvm_build", type=Path)
    parser.add_argument("--trusted-build", type=Path)
    args = parser.parse_args()
    builds = [("C", args.c_build), ("target verified", args.bvm_build)]
    if args.trusted_build is not None:
        for behavior in ("climate", "fault", "report"):
            path = Path("generated", behavior, "package.bvmp")
            if (args.bvm_build / path).read_bytes() != (args.trusted_build / path).read_bytes():
                raise ValueError(f"{behavior}: compiler artifacts differ between BVM variants")
        builds.append(("trusted embedded", args.trusted_build))
    for name, build in builds:
        stacks = check(build)
        symbols = subprocess.check_output([
            build_tool(build, "CMAKE_NM"), "--defined-only", str(build / "zephyr/zephyr.elf"),
        ], text=True)
        has_vm = re.search(r"\bbvm_exec_inst\b", symbols) is not None
        if has_vm != (name != "C"):
            raise ValueError(f"{name}: unexpected presence or absence of the BVM executor")
        if name == "target verified":
            for symbol in ("bvm_package_verify", "bvm_sha256_init"):
                if not re.search(rf"\b{symbol}\b", symbols):
                    raise ValueError(f"{name}: missing {symbol}")
        elif re.search(r"\bbvm_(?:package_\w+|sha256_\w+|exec_raw)\b", symbols):
            raise ValueError(f"{name}: unexpected package, SHA or raw execution symbol")
        print(f"{name}: both traces match; " + ", ".join(
            f"{label} stack {used}/{capacity} B" for label, (used, capacity) in stacks.items()))


if __name__ == "__main__":
    main()
