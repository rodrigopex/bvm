# Every repository input that lizpc reads: the CLI, every compiler module, the
# assembler and package tools and the ISA specification. Set BVM_ROOT to the
# repository root before including. The host tests and the Zephyr sample share
# this list so generated C is rebuilt whenever any of these inputs changes.
file(GLOB BVM_LIZPC_FRONTEND_MODULES CONFIGURE_DEPENDS
    "${BVM_ROOT}/frontends/lizp/*.py")
set(BVM_LIZPC_DEPENDS
    "${BVM_ROOT}/tools/lizpc"
    "${BVM_ROOT}/tools/bvm_asm.py"
    "${BVM_ROOT}/tools/bvm_package.py"
    "${BVM_ROOT}/spec/isa-v0.json"
    ${BVM_LIZPC_FRONTEND_MODULES})
