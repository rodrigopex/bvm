/* Generated from spec/isa-v0.json by tools/bvm_asm.py. */
#ifndef BVM_ISA_V0_H
#define BVM_ISA_V0_H

enum {
    BVM_OP_HALT = 0,
    BVM_OP_PUSH = 1,
    BVM_OP_LOAD = 2,
    BVM_OP_STORE = 3,
    BVM_OP_DROP = 4,
    BVM_OP_JMP = 5,
    BVM_OP_JZ = 6,
    BVM_OP_NATIVE = 7,
    BVM_OP_COUNT = 8
};

enum {
    BVM_LITERAL_BOOL = 0,
    BVM_LITERAL_I32 = 1,
    BVM_LITERAL_U32 = 2
};

#define BVM_ISA_V0_WIDTHS { 1, 6, 3, 3, 1, 3, 3, 3 }

#endif
