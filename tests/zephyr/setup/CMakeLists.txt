cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(bvm_phase4_setup)

get_filename_component(BVM_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." ABSOLUTE)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(GENERATED "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(SETUP_FIXTURE "${BVM_ROOT}/tests/fixtures/native_setup")
set(LIZP_DEPENDENCIES
    "${BVM_ROOT}/tools/lizpc"
    "${BVM_ROOT}/frontends/lizp/cli.py"
    "${BVM_ROOT}/frontends/lizp/native_build.py"
    "${BVM_ROOT}/frontends/lizp/ir.py"
    "${BVM_ROOT}/frontends/lizp/lower.py"
    "${BVM_ROOT}/frontends/lizp/macros.py"
    "${BVM_ROOT}/frontends/lizp/package.py"
    "${BVM_ROOT}/frontends/lizp/reader.py"
    "${BVM_ROOT}/frontends/lizp/resolve.py"
    "${BVM_ROOT}/tools/bvm_asm.py"
    "${BVM_ROOT}/tools/bvm_package.py"
    "${BVM_ROOT}/spec/isa-v0.json"
    "${BVM_ROOT}/spec/package-v1.md")

function(generate_setup source output_dir)
    add_custom_command(
        OUTPUT "${output_dir}/package.bvmp" "${output_dir}/package.inc"
               "${output_dir}/resources.json" "${output_dir}/bvm_manifest.h"
               "${output_dir}/bvm_manifest.c"
        COMMAND "${Python3_EXECUTABLE}" -B "${BVM_ROOT}/tools/lizpc"
                "${source}" --emit package
                --declarations sampling.h --out-dir "${output_dir}"
        DEPENDS "${source}" "${SETUP_FIXTURE}/sampling.h" ${LIZP_DEPENDENCIES}
        WORKING_DIRECTORY "${BVM_ROOT}"
        VERBATIM)
endfunction()

generate_setup("${SETUP_FIXTURE}/setup.lizp" "${GENERATED}")
generate_setup("${CMAKE_CURRENT_SOURCE_DIR}/rejected-threshold.lizp"
               "${GENERATED}/rejected-threshold")
add_custom_target(bvm_phase4_artifacts
    DEPENDS "${GENERATED}/bvm_manifest.c" "${GENERATED}/bvm_manifest.h"
            "${GENERATED}/package.inc" "${GENERATED}/rejected-threshold/package.inc")
add_dependencies(app bvm_phase4_artifacts)

target_sources(app PRIVATE
    "${BVM_ROOT}/core/bvm.c"
    "${BVM_ROOT}/core/bvm_package.c"
    "${BVM_ROOT}/core/bvm_package_flow.c"
    "${BVM_ROOT}/core/bvm_sha256.c"
    "${SETUP_FIXTURE}/sampling.c"
    "${SETUP_FIXTURE}/runtime.c"
    "${GENERATED}/bvm_manifest.c"
    src/main.c)
target_include_directories(app PRIVATE
    "${BVM_ROOT}/core"
    "${SETUP_FIXTURE}"
    "${GENERATED}")
target_compile_options(app PRIVATE
    -Wstrict-prototypes -Werror=strict-prototypes -Werror=old-style-definition)
