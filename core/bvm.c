#include "bvm.h"
#include "bvm_isa_v0.h"

#include <limits.h>

_Static_assert(CHAR_BIT == 8, "ISA v0 requires 8-bit bytes");
_Static_assert(sizeof(uint32_t) == 4, "ISA v0 requires 32-bit cells");

static size_t instruction_width(uint8_t op)
{
    static const uint8_t widths[BVM_OP_COUNT] = BVM_ISA_V0_WIDTHS;
    return op < (uint8_t)BVM_OP_COUNT ? widths[op] : 0u;
}

struct bvm_native_stack {
    uint32_t *cells;
    size_t args_left;
    size_t results_written;
    size_t result_limit;
    bool failed;
};

bool bvm_native_pop(struct bvm_native_stack *stack, uint32_t *cell)
{
    if (stack->failed || stack->args_left == 0u || cell == NULL) {
        stack->failed = true;
        return false;
    }
    --stack->args_left;
    *cell = stack->cells[stack->args_left];
    return true;
}

bool bvm_native_push(struct bvm_native_stack *stack, uint32_t cell)
{
    if (stack->failed || stack->args_left != 0u ||
        stack->results_written == stack->result_limit) {
        stack->failed = true;
        return false;
    }
    stack->cells[stack->results_written] = cell;
    ++stack->results_written;
    return true;
}

static uint16_t read_u16(const uint8_t *bytes)
{
    return (uint16_t)((uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8));
}

static uint32_t read_u32(const uint8_t *bytes)
{
    return (uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8) |
           ((uint32_t)bytes[2] << 16) | ((uint32_t)bytes[3] << 24);
}

static enum bvm_status call_native(const struct bvm *vm, size_t id, size_t *depth)
{
    if (id >= vm->native_count || vm->natives[id].call == NULL) {
        return BVM_ERR_NATIVE;
    }
    const struct bvm_native *binding = &vm->natives[id];
    if (binding->args > *depth) {
        return BVM_ERR_STACK;
    }
    const size_t base = *depth - binding->args;
    if (binding->results > vm->stack_capacity - base) {
        return BVM_ERR_STACK;
    }
    struct bvm_native_stack frame = {
        .cells = vm->stack == NULL ? NULL : &vm->stack[base],
        .args_left = binding->args,
        .result_limit = binding->results,
    };
    const int result = binding->call(&frame, binding->user);
    if (result < 0) {
        return BVM_ERR_NATIVE;
    }
    if ((unsigned int)result != binding->results || frame.failed ||
        frame.args_left != 0u || frame.results_written != binding->results) {
        return BVM_ERR_NATIVE_EFFECT;
    }
    *depth = base + frame.results_written;
    return BVM_OK;
}

static bool branch_boundary(const uint8_t *code, size_t next, size_t target)
{
    /* Scan only skipped instructions, never bytes past the target. */
    size_t offset = next;
    while (offset < target) {
        const size_t width = instruction_width(code[offset]);
        if (width == 0u || width > target - offset) {
            return false;
        }
        offset += width;
    }
    return true;
}

static enum bvm_status run(struct bvm *vm)
{
    size_t pc = 0u;
    size_t depth = 0u;
    while (pc < vm->code_size) {
        const uint8_t op = vm->code[pc];
        const size_t width = instruction_width(op);
        if (width > vm->code_size - pc) {
            return BVM_ERR_OPERAND;
        }
        const uint8_t *operand = &vm->code[pc + 1u];
        /* Unknown opcodes have zero width and go straight to default. */
        pc += width;

        switch (op) {
        case (uint8_t)BVM_OP_HALT:
            vm->result_count = depth;
            return BVM_OK;
        case (uint8_t)BVM_OP_PUSH: {
            const uint32_t cell = read_u32(&operand[1]);
            const uint8_t type = operand[0];
            if ((type != (uint8_t)BVM_LITERAL_BOOL && type != (uint8_t)BVM_LITERAL_I32 &&
                 type != (uint8_t)BVM_LITERAL_U32) || (type == (uint8_t)BVM_LITERAL_BOOL && cell > 1u)) {
                return BVM_ERR_OPERAND;
            }
            if (depth == vm->stack_capacity) {
                return BVM_ERR_STACK;
            }
            vm->stack[depth] = cell;
            ++depth;
            break;
        }
        case (uint8_t)BVM_OP_LOAD:
        case (uint8_t)BVM_OP_STORE: {
            const size_t slot = read_u16(operand);
            if (slot >= vm->data_capacity) {
                return BVM_ERR_DATA;
            }
            if (op == (uint8_t)BVM_OP_LOAD) {
                if (depth == vm->stack_capacity) {
                    return BVM_ERR_STACK;
                }
                vm->stack[depth] = vm->data[slot];
                ++depth;
            } else {
                if (depth == 0u) {
                    return BVM_ERR_STACK;
                }
                --depth;
                vm->data[slot] = vm->stack[depth];
            }
            break;
        }
        case (uint8_t)BVM_OP_DROP:
            if (depth == 0u) {
                return BVM_ERR_STACK;
            }
            --depth;
            break;
        case (uint8_t)BVM_OP_JMP:
        case (uint8_t)BVM_OP_JZ: {
            const size_t target = read_u16(operand);
            if (target < pc || target >= vm->code_size) {
                return BVM_ERR_BRANCH;
            }
            if (op == (uint8_t)BVM_OP_JZ) {
                if (depth == 0u) {
                    return BVM_ERR_STACK;
                }
                --depth;
                const uint32_t condition = vm->stack[depth];
                if (condition > 1u) {
                    return BVM_ERR_OPERAND;
                }
                if (condition != 0u) {
                    break;
                }
            }
            if (!branch_boundary(vm->code, pc, target)) {
                return BVM_ERR_BRANCH;
            }
            pc = target;
            break;
        }
        case (uint8_t)BVM_OP_NATIVE: {
            const enum bvm_status status = call_native(vm, read_u16(operand), &depth);
            if (status != BVM_OK) {
                return status;
            }
            break;
        }
        default:
            return BVM_ERR_OPCODE;
        }
    }
    return BVM_ERR_NO_HALT;
}

enum bvm_status bvm_execute(struct bvm *vm)
{
    if (vm == NULL) {
        return BVM_ERR_ARGUMENT;
    }
    if (vm->busy) {
        return BVM_ERR_BUSY;
    }
    vm->result_count = 0u;
    if (vm->code == NULL || vm->code_size == 0u || vm->code_size > (size_t)UINT16_MAX ||
        (vm->stack == NULL && vm->stack_capacity != 0u) ||
        (vm->data == NULL && vm->data_capacity != 0u) ||
        (vm->natives == NULL && vm->native_count != 0u)) {
        return BVM_ERR_ARGUMENT;
    }
    vm->busy = true;
    const enum bvm_status status = run(vm);
    vm->busy = false;
    return status;
}
