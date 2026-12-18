cmake_minimum_required(VERSION 3.20)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(bvm_msleep)
find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
get_filename_component(BVM_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." ABSOLUTE)
include("${BVM_ROOT}/cmake/bvm_lizpc_depends.cmake")
set(generated "${CMAKE_CURRENT_BINARY_DIR}/generated")
add_custom_command(
    OUTPUT "${generated}/bvm_machine_sleeper.c" "${generated}/bvm_machine_sleeper.h"
    COMMAND "${Python3_EXECUTABLE}" -B "${BVM_ROOT}/tools/lizpc"
            "${CMAKE_CURRENT_SOURCE_DIR}/machine.lizp" --emit vm
            --trait "${CMAKE_CURRENT_SOURCE_DIR}/sleepy.lizp"
            --behavior-source "${CMAKE_CURRENT_SOURCE_DIR}/policy.lizp"
            --declarations app.h --out-dir "${generated}"
    DEPENDS machine.lizp sleepy.lizp policy.lizp ${BVM_LIZPC_DEPENDS}
    VERBATIM)
target_sources(app PRIVATE main.c "${generated}/bvm_machine_sleeper.c"
    "${BVM_ROOT}/libraries/zephyr/bvm_zephyr.c"
    "${BVM_ROOT}/core/bvm.c" "${BVM_ROOT}/core/bvm_package.c"
    "${BVM_ROOT}/core/bvm_package_flow.c" "${BVM_ROOT}/core/bvm_sha256.c"
    "${BVM_ROOT}/core/bvm_vm.c")
target_include_directories(app PRIVATE . "${generated}"
    "${BVM_ROOT}/libraries/zephyr" "${BVM_ROOT}/core")
