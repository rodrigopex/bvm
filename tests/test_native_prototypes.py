#!/usr/bin/env python3
"""Require generated _Generic and strict-prototype checks to reject bad C APIs."""

import subprocess
import sys
import tempfile
from pathlib import Path


VALID = """\
#include <stdbool.h>
#include <stdint.h>
bool sample_probe(void *user, bool enabled, int32_t threshold, uint32_t period);
int32_t sample_combine(void *user, int32_t prefix, bool value);
void sample_record(void *user, uint32_t period, int32_t threshold, bool enabled);
"""


def compile(compiler, generated_c, generated_dir, core_dir, temp, header, extra=()):
    (temp / "api.h").write_text(header, encoding="ascii")
    command = [
        compiler, "-std=c11", "-Wstrict-prototypes", "-Werror=strict-prototypes",
        "-Werror=old-style-definition", "-Werror", "-fsyntax-only",
        "-I", str(temp), "-I", str(generated_dir), "-I", str(core_dir),
        str(generated_c), *map(str, extra),
    ]
    return subprocess.run(command, capture_output=True, text=True)


def run():
    if len(sys.argv) != 5:
        raise SystemExit("usage: test_native_prototypes.py CC GENERATED_C GENERATED_DIR CORE_DIR")
    compiler, generated_c, generated_dir, core_dir = sys.argv[1:]
    generated_c, generated_dir, core_dir = map(Path, (generated_c, generated_dir, core_dir))
    cases = {
        "valid": (VALID, ()),
        "missing declaration": ("#include <stdint.h>\n", ()),
        "non-prototype declaration": (
            VALID.replace("int32_t sample_combine(void *user, int32_t prefix, bool value);",
                          "int32_t sample_combine();"), ()),
        "wrong argument order": (
            VALID.replace("bool enabled, int32_t threshold",
                          "int32_t threshold, bool enabled"), ()),
        "wrong signedness": (
            VALID.replace("int32_t prefix", "uint32_t prefix"), ()),
        "wrong result": (
            VALID.replace("bool sample_probe", "int32_t sample_probe"), ()),
        "varargs": (
            VALID.replace("void *user, bool enabled, int32_t threshold, uint32_t period",
                          "void *user, ..."), ()),
    }
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        for name, (header, extra) in cases.items():
            result = compile(compiler, generated_c, generated_dir, core_dir, temp, header, extra)
            if (name == "valid") != (result.returncode == 0):
                raise AssertionError(
                    f"{name} prototype result {result.returncode}:\n{result.stdout}{result.stderr}")

        (temp / "api.h").write_text(VALID, encoding="ascii")
        old_style = temp / "old_style.c"
        old_style.write_text(
            '#include "api.h"\n'
            'int32_t sample_combine(user, prefix, value)\n'
            'void *user;\nint32_t prefix;\nbool value;\n'
            '{ (void)user; (void)value; return prefix; }\n',
            encoding="ascii")
        result = compile(compiler, generated_c, generated_dir, core_dir, temp, VALID,
                        (old_style,))
        if result.returncode == 0:
            raise AssertionError("old-style function definition unexpectedly compiled")


if __name__ == "__main__":
    run()
