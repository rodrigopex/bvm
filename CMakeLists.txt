cmake_minimum_required(VERSION 3.20)
project(bvm LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(BVM_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
if(CMAKE_C_COMPILER_ID MATCHES "^(AppleClang|Clang|GNU)$")
    add_compile_options(-Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Werror)
    if(BVM_SANITIZERS)
        set(bvm_sanitizer_flags
            -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer)
    endif()
elseif(BVM_SANITIZERS)
    message(FATAL_ERROR "BVM_SANITIZERS requires GCC or Clang")
endif()

add_library(bvm STATIC core/bvm.c)
target_include_directories(bvm PUBLIC core)
if(BVM_SANITIZERS)
    target_compile_options(bvm PRIVATE ${bvm_sanitizer_flags})
    target_link_options(bvm INTERFACE -fsanitize=address,undefined)
endif()

include(CTest)
if(BUILD_TESTING)
    find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
    set(assembler "${PROJECT_SOURCE_DIR}/tools/bvm_asm.py")
    set(counter_source "${PROJECT_SOURCE_DIR}/samples/host/counter.asm")
    set(counter_bytes "${PROJECT_BINARY_DIR}/counter.inc")
    add_custom_command(
        OUTPUT "${counter_bytes}"
        COMMAND "${Python3_EXECUTABLE}" "${assembler}" assemble
                "${counter_source}" "${counter_bytes}" --c-include
        DEPENDS "${counter_source}" "${assembler}" "${PROJECT_SOURCE_DIR}/spec/isa-v0.json"
        VERBATIM)
    add_executable(bvm_counter samples/host/counter.c "${counter_bytes}")
    target_include_directories(bvm_counter PRIVATE "${PROJECT_BINARY_DIR}")
    target_link_libraries(bvm_counter PRIVATE bvm)
    add_executable(bvm_runtime_test tests/test_bvm.c)
    target_link_libraries(bvm_runtime_test PRIVATE bvm)
    if(BVM_SANITIZERS)
        target_compile_options(bvm_counter PRIVATE ${bvm_sanitizer_flags})
        target_compile_options(bvm_runtime_test PRIVATE ${bvm_sanitizer_flags})
    endif()

    add_test(NAME isa_header COMMAND "${Python3_EXECUTABLE}" "${assembler}" check-header)
    add_test(NAME assembler COMMAND "${Python3_EXECUTABLE}" -B "${PROJECT_SOURCE_DIR}/tests/test_assembler.py")
    add_test(NAME runtime COMMAND bvm_runtime_test)
    add_test(NAME counter COMMAND bvm_counter)
endif()
