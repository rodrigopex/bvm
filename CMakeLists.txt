cmake_minimum_required(VERSION 3.20)
project(bvm LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(BVM_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
if(CMAKE_C_COMPILER_ID MATCHES "^(AppleClang|Clang|GNU)$")
    add_compile_options(-Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Werror)
    set(bvm_strict_prototype_flags
        -Wstrict-prototypes -Werror=strict-prototypes -Werror=old-style-definition)
    if(BVM_SANITIZERS)
        set(bvm_sanitizer_flags
            -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer)
    endif()
elseif(BVM_SANITIZERS)
    message(FATAL_ERROR "BVM_SANITIZERS requires GCC or Clang")
endif()

add_library(bvm STATIC core/bvm.c core/bvm_package.c core/bvm_package_flow.c core/bvm_sha256.c
                       core/bvm_behavior.c core/bvm_vm.c)
target_include_directories(bvm PUBLIC core)
if(BVM_SANITIZERS)
    target_compile_options(bvm PRIVATE ${bvm_sanitizer_flags})
    target_link_options(bvm INTERFACE -fsanitize=address,undefined)
endif()

include(CTest)
if(BUILD_TESTING)
    find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
    set(assembler "${PROJECT_SOURCE_DIR}/tools/bvm_asm.py")
    set(counter_source "${PROJECT_SOURCE_DIR}/tests/fixtures/counter.asm")
    set(counter_bytes "${PROJECT_BINARY_DIR}/counter.inc")
    add_custom_command(
        OUTPUT "${counter_bytes}"
        COMMAND "${Python3_EXECUTABLE}" "${assembler}" assemble
                "${counter_source}" "${counter_bytes}" --c-include
        DEPENDS "${counter_source}" "${assembler}" "${PROJECT_SOURCE_DIR}/spec/isa-v0.json"
        VERBATIM)
    add_executable(bvm_counter tests/fixtures/counter.c "${counter_bytes}")
    target_include_directories(bvm_counter PRIVATE "${PROJECT_BINARY_DIR}")
    target_link_libraries(bvm_counter PRIVATE bvm)
    add_executable(bvm_runtime_test tests/test_bvm.c)
    target_link_libraries(bvm_runtime_test PRIVATE bvm)
    add_executable(bvm_package_test tests/test_bvm_package.c)
    target_link_libraries(bvm_package_test PRIVATE bvm)
    set(vm_fixture_generator "${PROJECT_SOURCE_DIR}/tests/make_vm_fixtures.py")
    set(vm_fixtures "${PROJECT_BINARY_DIR}/vm_fixtures.inc")
    add_custom_command(OUTPUT "${vm_fixtures}"
        COMMAND "${Python3_EXECUTABLE}" -B "${vm_fixture_generator}" "${vm_fixtures}"
        DEPENDS "${vm_fixture_generator}" VERBATIM)
    add_executable(bvm_vm_test tests/test_bvm_vm.c "${vm_fixtures}")
    target_include_directories(bvm_vm_test PRIVATE "${PROJECT_BINARY_DIR}")
    target_link_libraries(bvm_vm_test PRIVATE bvm)
    add_test(NAME vm_activation COMMAND bvm_vm_test)
    add_executable(bvm_admission_adapter tests/admission_adapter.c)
    target_link_libraries(bvm_admission_adapter PRIVATE bvm)
    add_executable(bvm_host_proof_runner tests/host_proof/runner.c)
    target_link_libraries(bvm_host_proof_runner PRIVATE bvm)

    set(setup_dir "${PROJECT_SOURCE_DIR}/tests/fixtures/native_setup")
    set(setup_generated "${PROJECT_BINARY_DIR}/generated/phase4-setup")
    set(setup_outputs
        "${setup_generated}/package.bvmp"
        "${setup_generated}/package.inc"
        "${setup_generated}/resources.json"
        "${setup_generated}/bvm_manifest.h"
        "${setup_generated}/bvm_manifest.c")
    set(native_generator_dependencies
        "${PROJECT_SOURCE_DIR}/tools/lizpc"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/cli.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/native_build.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/ir.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/lower.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/macros.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/package.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/reader.py"
        "${PROJECT_SOURCE_DIR}/frontends/lizp/resolve.py"
        "${PROJECT_SOURCE_DIR}/tools/bvm_asm.py"
        "${PROJECT_SOURCE_DIR}/tools/bvm_package.py"
        "${PROJECT_SOURCE_DIR}/spec/isa-v0.json"
        "${PROJECT_SOURCE_DIR}/spec/package-v1.md")
    add_custom_command(
        OUTPUT ${setup_outputs}
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${setup_generated}"
        COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tools/lizpc"
                "${setup_dir}/setup.lizp" --emit package
                --declarations "sampling.h"
                --out-dir "${setup_generated}"
        DEPENDS
            "${setup_dir}/setup.lizp"
            "${setup_dir}/sampling.h" "${PROJECT_SOURCE_DIR}/core/bvm.h"
            "${PROJECT_SOURCE_DIR}/core/bvm_package.h" ${native_generator_dependencies}
        WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
        VERBATIM)
    add_custom_target(bvm_setup_artifacts DEPENDS ${setup_outputs})
    set(adapter_fixture "${PROJECT_SOURCE_DIR}/tests/fixtures/native_adapter")
    set(adapter_generated "${PROJECT_BINARY_DIR}/generated/native-adapter")
    set(adapter_outputs
        "${adapter_generated}/package.bvmp"
        "${adapter_generated}/package.inc"
        "${adapter_generated}/resources.json"
        "${adapter_generated}/bvm_manifest.h"
        "${adapter_generated}/bvm_manifest.c")
    add_custom_command(
        OUTPUT ${adapter_outputs}
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${adapter_generated}"
        COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tools/lizpc"
                "${adapter_fixture}/adapter.lizp" --emit package
                --declarations "api.h"
                --out-dir "${adapter_generated}"
        DEPENDS
            "${adapter_fixture}/adapter.lizp"
            "${adapter_fixture}/api.h" "${PROJECT_SOURCE_DIR}/core/bvm.h"
            "${PROJECT_SOURCE_DIR}/core/bvm_package.h" ${native_generator_dependencies}
        WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
        VERBATIM)
    add_custom_target(bvm_native_adapter_artifacts DEPENDS ${adapter_outputs})
    add_executable(bvm_native_setup_test
        "${setup_dir}/test.c"
        "${setup_dir}/sampling.c"
        "${setup_dir}/runtime.c"
        "${setup_generated}/bvm_manifest.c"
        "${setup_generated}/package.inc"
        "${setup_generated}/bvm_manifest.h")
    add_dependencies(bvm_native_setup_test bvm_setup_artifacts)
    target_include_directories(bvm_native_setup_test PRIVATE
        "${setup_dir}" "${setup_generated}" core)
    target_link_libraries(bvm_native_setup_test PRIVATE bvm)
    target_compile_options(bvm_native_setup_test PRIVATE ${bvm_strict_prototype_flags})
    add_test(NAME native_setup COMMAND bvm_native_setup_test
             "${setup_generated}/package.bvmp")
    add_executable(bvm_native_setup_conformance
        tests/native_setup_conformance.c
        "${setup_dir}/sampling.c"
        "${setup_dir}/runtime.c"
        "${setup_generated}/bvm_manifest.c"
        "${setup_generated}/package.inc"
        "${setup_generated}/bvm_manifest.h")
    add_dependencies(bvm_native_setup_conformance bvm_setup_artifacts)
    target_include_directories(bvm_native_setup_conformance PRIVATE
        "${setup_dir}" "${setup_generated}" core)
    target_link_libraries(bvm_native_setup_conformance PRIVATE bvm)
    target_compile_options(bvm_native_setup_conformance PRIVATE ${bvm_strict_prototype_flags})
    add_test(NAME native_setup_conformance
             COMMAND bvm_native_setup_conformance "${setup_generated}/package.bvmp")

    set(setup_sample "${PROJECT_SOURCE_DIR}/samples/host/setup")
    set(sample_generated "${PROJECT_BINARY_DIR}/generated/setup-sample")
    set(sample_sources "${sample_generated}/bvm_manifest.c"
        "${sample_generated}/bvm_manifest.h" "${sample_generated}/bvm_behavior_setup.h"
        "${sample_generated}/package.inc")
    add_custom_command(
        OUTPUT ${sample_sources}
        BYPRODUCTS "${sample_generated}/package.bvmp" "${sample_generated}/resources.json"
        COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tools/lizpc"
                "${setup_sample}/setup.lizp"
                --declarations setup_native.h --out-dir "${sample_generated}"
                --embedded-instance bvm_behavior_setup --grant 1
        DEPENDS "${setup_sample}/setup.lizp" "${setup_sample}/setup_native.h"
                ${native_generator_dependencies}
        WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
        VERBATIM)
    add_executable(bvm_setup_sample "${setup_sample}/main.c" ${sample_sources})
    target_include_directories(bvm_setup_sample PRIVATE "${setup_sample}" "${sample_generated}")
    target_link_libraries(bvm_setup_sample PRIVATE bvm)
    target_compile_options(bvm_setup_sample PRIVATE ${bvm_strict_prototype_flags})

    add_executable(bvm_native_adapter_test
        tests/fixtures/native_adapter/test.c
        tests/fixtures/native_adapter/api.c
        "${adapter_generated}/bvm_manifest.c"
        "${adapter_generated}/package.inc"
        "${adapter_generated}/bvm_manifest.h")
    add_dependencies(bvm_native_adapter_test bvm_native_adapter_artifacts)
    target_include_directories(bvm_native_adapter_test PRIVATE
        "${adapter_fixture}" "${adapter_generated}" core)
    target_link_libraries(bvm_native_adapter_test PRIVATE bvm)
    target_compile_options(bvm_native_adapter_test PRIVATE ${bvm_strict_prototype_flags})
    add_test(NAME native_adapter_generated_runtime COMMAND bvm_native_adapter_test)
    add_test(NAME native_adapter_prototype_rejections
             COMMAND "${Python3_EXECUTABLE}" -B
                     "${PROJECT_SOURCE_DIR}/tests/test_native_prototypes.py"
                     "${CMAKE_C_COMPILER}"
                     "${adapter_generated}/bvm_manifest.c"
                     "${adapter_generated}"
                     "${PROJECT_SOURCE_DIR}/core")
    set_tests_properties(native_adapter_prototype_rejections PROPERTIES
                         WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}")
    add_test(NAME lizp_native_build
             COMMAND "${Python3_EXECUTABLE}" -B -m unittest
                     frontends.lizp.tests.test_native_build)
    add_test(NAME lizpc
             COMMAND "${Python3_EXECUTABLE}" -B -m unittest
                     frontends.lizp.tests.test_cli)
    add_test(NAME native_setup_variants
             COMMAND "${Python3_EXECUTABLE}" -B
                     "${PROJECT_SOURCE_DIR}/tests/test_native_setup.py"
                     "$<TARGET_FILE:bvm_native_setup_conformance>"
                     "${setup_dir}/setup.lizp"
                     "${setup_generated}/resources.json"
                     "${setup_generated}/package.bvmp")
    set_tests_properties(lizp_native_build lizpc PROPERTIES
                         WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}")
    set_tests_properties(native_setup_variants PROPERTIES
                         WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}")
    if(BVM_SANITIZERS)
        target_compile_options(bvm_counter PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_runtime_test PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_package_test PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_vm_test PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_admission_adapter PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_host_proof_runner PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_setup_sample PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_native_setup_test PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_native_setup_conformance PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_native_adapter_test PRIVATE ${bvm_sanitizer_flags})
    endif()

    add_test(NAME isa_header COMMAND "${Python3_EXECUTABLE}" "${assembler}" check-header)
    add_test(NAME assembler COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tests/test_assembler.py")
    add_test(NAME package_analysis
             COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tests/test_package_analysis.py")
    add_test(NAME lizp_frontend
             COMMAND "${Python3_EXECUTABLE}" -B -m unittest
                     frontends.lizp.tests.test_frontend)
    add_test(NAME lizp_lowering
             COMMAND "${Python3_EXECUTABLE}" -B -m unittest
                     frontends.lizp.tests.test_lower)
    add_test(NAME lizp_package
             COMMAND "${Python3_EXECUTABLE}" -B -m unittest
                     frontends.lizp.tests.test_package)
    set_tests_properties(lizp_frontend lizp_lowering lizp_package PROPERTIES
                         WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}")
    add_test(NAME admission_conformance
             COMMAND "${Python3_EXECUTABLE}" -B
                     "${PROJECT_SOURCE_DIR}/tests/test_admission_conformance.py"
                     "$<TARGET_FILE:bvm_admission_adapter>")
    add_test(NAME runtime COMMAND bvm_runtime_test)
    add_test(NAME counter COMMAND bvm_counter)
    add_test(NAME package COMMAND bvm_package_test)
    set_tests_properties(package PROPERTIES WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}/spec")
    add_test(NAME host_proof_reference
             COMMAND "${Python3_EXECUTABLE}" -B -c
                     "from tests.host_proof.run import verify_reference; verify_reference()")
    add_test(NAME host_proof
             COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tests/host_proof/run.py"
                     --runner "$<TARGET_FILE:bvm_host_proof_runner>"
                     --output "${PROJECT_BINARY_DIR}/generated/phase3c-proof.bvmp")
    set_tests_properties(host_proof_reference host_proof PROPERTIES
                         WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}")
endif()
