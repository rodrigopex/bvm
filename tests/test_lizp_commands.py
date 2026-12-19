"""bvm_lizpc() records exactly the lizpc invocations it builds (spec/lizp-commands-v1.md).

Usage: test_lizp_commands.py CMAKE OUTPUT_DIR. All files stay under OUTPUT_DIR.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from frontends.lizp.analysis import check  # noqa: E402

FIXTURE = """cmake_minimum_required(VERSION 3.20)
project(lizp_commands LANGUAGES NONE)
set(Python3_EXECUTABLE "{python}")
include("{root}/cmake/bvm_lizpc.cmake")
set(msleep "{root}/samples/zephyr/msleep")
bvm_lizpc(
    OUTPUT "${{CMAKE_BINARY_DIR}}/vm/bvm_machine_sleeper.c"
    ARGS "${{msleep}}/machine.lizp" --emit vm --trait "${{msleep}}/sleepy.lizp"
         --behavior-source "${{msleep}}/policy.lizp" --declarations app.h
         --out-dir "${{CMAKE_BINARY_DIR}}/vm"
    INPUTS "${{msleep}}/machine.lizp" "${{msleep}}/sleepy.lizp" "${{msleep}}/policy.lizp"
           "${{msleep}}/machine.lizp")
bvm_lizpc(
    OUTPUT "${{CMAKE_BINARY_DIR}}/odd/bvm_manifest.c"
    ARGS "{odd_name}/hello.lizp" --declarations hello_native.h
         --embedded-instance bvm_behavior_hello --trusted-embedded
         --out-dir "${{CMAKE_BINARY_DIR}}/odd"
    INPUTS "{odd_name}/hello.lizp"
    WORKING_DIRECTORY "${{CMAKE_CURRENT_SOURCE_DIR}}")
add_custom_target(all_lizp ALL DEPENDS
    "${{CMAKE_BINARY_DIR}}/vm/bvm_machine_sleeper.c" "${{CMAKE_BINARY_DIR}}/odd/bvm_manifest.c")
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cmake")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        shutil.rmtree(args.output)
    source, build = args.output / "source", args.output / "build"
    # Space, configure-style @x@ and non-ASCII must survive. CMake treats '\\' as a
    # path separator and cannot quote '"', so neither appears in CMake paths.
    odd_name = "odd dir @x@ é"
    odd = source / odd_name
    odd.mkdir(parents=True)
    shutil.copy(ROOT / "samples/zephyr/hello/hello.lizp", odd / "hello.lizp")
    cmake_path = lambda path: str(path).replace("\\", "/")
    (source / "CMakeLists.txt").write_text(FIXTURE.format(
        python=cmake_path(sys.executable), root=cmake_path(ROOT),
        odd_name=odd_name), encoding="utf-8")

    def run(*command):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise SystemExit(f"{' '.join(map(str, command))} failed:\n{result.stdout}{result.stderr}")

    run(args.cmake, "-S", source, "-B", build)
    commands_file = build / "lizp_commands.json"
    data = json.loads(commands_file.read_text(encoding="utf-8"))
    assert data["version"] == 1, data
    msleep, hello = data["commands"]
    assert set(msleep) == {"directory", "arguments", "inputs"}, msleep
    sample = ROOT / "samples/zephyr/msleep"
    assert msleep["directory"] == str(build), msleep["directory"]
    assert msleep["inputs"] == [str(sample / name) for name in
                                ("machine.lizp", "sleepy.lizp", "policy.lizp")], msleep["inputs"]
    assert msleep["arguments"][:3] == [str(sample / "machine.lizp"), "--emit", "vm"], msleep
    assert hello["directory"] == str(source), hello["directory"]
    assert hello["arguments"][0] == f"{odd_name}/hello.lizp", hello["arguments"]
    assert hello["inputs"] == [str(odd / "hello.lizp")], hello["inputs"]

    issues = {}
    for command in data["commands"]:
        found = check(command["arguments"], directory=command["directory"])
        assert not [issue for issue in found if issue.severity == "error"], found
        issues[command["inputs"][0]] = [issue.code for issue in found]
    assert issues[msleep["inputs"][0]] == ["W_ZEPHYR_MSLEEP"], issues
    assert not (build / "vm").exists(), "check() must not write outputs"

    # Reconfiguring with unchanged commands keeps the file untouched.
    before = os.stat(commands_file).st_mtime_ns
    run(args.cmake, "-S", source, "-B", build)
    assert os.stat(commands_file).st_mtime_ns == before, "unchanged file was rewritten"

    # The recorded commands are the ones the build runs.
    run(args.cmake, "--build", build)
    assert (build / "vm/bvm_machine_sleeper.c").is_file()
    assert (build / "odd/bvm_manifest.c").is_file()
    print("lizp_commands: 2 commands recorded, checked and built")


if __name__ == "__main__":
    main()
