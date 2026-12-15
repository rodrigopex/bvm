cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(bvm_calculator)

include(../behavior.cmake)
bvm_sample_runtime()
bvm_sample_behavior(calculator calculator_native.h)
