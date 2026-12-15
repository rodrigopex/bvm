#!/usr/bin/env python3
"""Exercise generated setup variants against the independent C verifier/runtime."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from frontends.lizp.native_build import build


def run():
    if len(sys.argv) != 5:
        raise SystemExit(
            "usage: test_native_setup.py RUNNER SOURCE RESOURCES PACKAGE")
    runner, source, resources, base_package = map(Path, sys.argv[1:])
    report = json.loads(resources.read_text(encoding="ascii"))
    assert report == {
        "binding_slots": 4,
        "data_cells": 2,
        "entries": [
            {"code_bytes": 70, "fuel": 18, "id": 0,
             "instruction_count": 20, "stack_cells": 2},
            {"code_bytes": 10, "fuel": 3, "id": 1,
             "instruction_count": 3, "stack_cells": 1},
            {"code_bytes": 10, "fuel": 3, "id": 2,
             "instruction_count": 3, "stack_cells": 1},
        ],
        "package_bytes": 228,
        "persistent_cells": 0,
        "private_cells": 2,
        "stack_cells": 2,
        "verifier_scratch_bytes": 262,
    }

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        original = source.read_text(encoding="utf-8")
        for name, text, mode in (
            ("invalid-threshold", original.replace("35", "101", 1), "app-error"),
            ("invalid-period", original.replace("1000", "0", 1), "period-error"),
        ):
            variant_source = root / f"{name}.lizp"
            variant_source.write_text(text, encoding="utf-8")
            output = root / name
            build(variant_source, "sampling.h", output)
            package = output / "package.bvmp"
            assert package.stat().st_size == report["package_bytes"]
            embedded = bytes(int(value.strip(), 16) for value in
                             (output / "package.inc").read_text(encoding="ascii").split(","))
            assert embedded == package.read_bytes()
            subprocess.run([str(runner), str(package), mode], check=True)

        for name, before, after in (
            ("stale-entry-id", "(entry-abi normal 2", "(entry-abi normal 3"),
            ("stale-signature", "(native sampling.set-period (u32)",
             "(native sampling.set-period (i32)"),
            ("stale-effects", ":id 11 :effects nonblocking", ":id 11 :effects inline-safe"),
        ):
            assert original.count(before) == 1
            variant_source = root / f"{name}.lizp"
            variant_source.write_text(original.replace(before, after), encoding="utf-8")
            output = root / name
            build(variant_source, "sampling.h", output)
            subprocess.run([str(runner), str(output / "package.bvmp"), "stale"], check=True)

        corrupted = root / "corrupt-digest.bvmp"
        digest_variant = bytearray(base_package.read_bytes())
        digest_variant[18] ^= 0x01
        corrupted.write_bytes(digest_variant)
        subprocess.run([str(runner), str(corrupted), "stale"], check=True)


if __name__ == "__main__":
    run()
