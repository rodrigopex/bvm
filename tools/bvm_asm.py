"""Assemble and disassemble the BVM ISA v0 trusted-host fixture format."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys


@dataclass(frozen=True)
class Opcode:
    name: str
    code: int
    operand: str

    @property
    def width(self) -> int:
        return {"none": 1, "literal": 6, "u16": 3, "target": 3}[self.operand]


ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "spec/isa-v0.json").read_text(encoding="utf-8"))
OPCODES = sorted((Opcode(*row) for row in SPEC["opcodes"]), key=lambda op: op.code)
BY_NAME = {op.name: op for op in OPCODES}
BY_CODE = {op.code: op for op in OPCODES}
TYPES = SPEC["literal_types"]
TYPE_NAMES = {tag: name for name, tag in TYPES.items()}
MAX_CODE = 0xffff
LABEL = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
INTEGER = re.compile(r"[+-]?(?:0x[0-9a-fA-F]+|[0-9]+)")


class FormatError(ValueError):
    """Invalid assembly or raw instruction encoding."""


@dataclass(frozen=True)
class Instruction:
    offset: int
    line: int
    op: Opcode
    args: list[str]


def number(token: str, low: int, high: int) -> int:
    if not INTEGER.fullmatch(token):
        raise FormatError(f"invalid integer {token!r}")
    # Ignore leading zeros and bound the conversion independently of Python's
    # configurable maximum decimal digit count. v0 values fit in ten digits.
    magnitude = token.lstrip("+-")
    hexadecimal = magnitude.startswith("0x")
    digits = (magnitude[2:] if hexadecimal else magnitude).lstrip("0") or "0"
    if len(digits) > (8 if hexadecimal else 10):
        raise FormatError(f"expected a value in {low}..{high}")
    value = int(digits, 16 if hexadecimal else 10)
    if token.startswith("-"):
        value = -value
    if not low <= value <= high:
        raise FormatError(f"expected a value in {low}..{high}, got {value}")
    return value


def encode(inst: Instruction, labels: dict[str, int]) -> bytes:
    op, args = inst.op, inst.args
    count = {"none": 0, "literal": 2, "u16": 1, "target": 1}[op.operand]
    if len(args) != count:
        raise FormatError(f"{op.name} expects {count} operand(s)")
    result = bytes([op.code])
    if op.operand == "literal":
        kind, token = args
        limits = {"bool": (0, 1), "i32": (-(1 << 31), (1 << 31) - 1),
                  "u32": (0, (1 << 32) - 1)}
        if kind not in TYPES:
            raise FormatError(f"unknown literal type {kind!r}")
        if kind == "bool" and token in ("false", "true"):
            token = str(int(token == "true"))
        value = number(token, *limits[kind])
        return result + bytes([TYPES[kind]]) + value.to_bytes(4, "little", signed=kind == "i32")
    if op.operand == "u16":
        return result + number(args[0], 0, 0xffff).to_bytes(2, "little")
    if op.operand == "target":
        label = args[0]
        if label not in labels:
            raise FormatError(f"unknown branch label {label!r}")
        target = labels[label]
        if target < inst.offset + op.width:
            raise FormatError("branch target must be forward")
        return result + target.to_bytes(2, "little")
    return result


def assemble(source: str) -> bytes:
    labels: dict[str, int] = {}
    instructions: list[Instruction] = []
    offset = 0
    for lineno, raw in enumerate(source.splitlines(), 1):
        words = raw.partition(";")[0].split()
        if not words:
            continue
        name, *args = words
        if name.endswith(":"):
            name = name[:-1]
            if args or not LABEL.fullmatch(name) or name in labels:
                raise FormatError(f"line {lineno}: invalid or duplicate label {name!r}")
            labels[name] = offset
            continue
        if name not in BY_NAME:
            raise FormatError(f"line {lineno}: unknown instruction {name!r}")
        op = BY_NAME[name]
        instructions.append(Instruction(offset, lineno, op, args))
        offset += op.width
        if offset > MAX_CODE:
            raise FormatError(f"line {lineno}: code exceeds {MAX_CODE} bytes")
    if not instructions:
        raise FormatError("empty program")
    for name, target in labels.items():
        if target == offset:
            raise FormatError(f"label {name!r} has no instruction")
    result = bytearray()
    for inst in instructions:
        try:
            result.extend(encode(inst, labels))
        except FormatError as exc:
            raise FormatError(f"line {inst.line}: {exc}") from exc
    return bytes(result)


def disassemble(code: bytes) -> str:
    if not 1 <= len(code) <= MAX_CODE:
        raise FormatError(f"code size must be in 1..{MAX_CODE} bytes")
    decoded: dict[int, tuple[Opcode, str | int]] = {}
    targets: set[int] = set()
    at = 0
    while at < len(code):
        op = BY_CODE.get(code[at])
        if op is None:
            raise FormatError(f"byte {at}: unknown opcode {code[at]}")
        end = at + op.width
        if end > len(code):
            raise FormatError(f"byte {at}: truncated {op.name}")
        arg: str | int = ""
        if op.operand == "literal":
            kind = TYPE_NAMES.get(code[at + 1])
            if kind is None:
                raise FormatError(f"byte {at}: unknown literal type {code[at + 1]}")
            value = int.from_bytes(code[at + 2:end], "little", signed=kind == "i32")
            if kind == "bool" and value > 1:
                raise FormatError(f"byte {at}: noncanonical bool")
            arg = f" {kind} {value}"
        elif op.operand in ("u16", "target"):
            value = int.from_bytes(code[at + 1:end], "little")
            if op.operand == "target":
                if not end <= value < len(code):
                    raise FormatError(f"byte {at}: branch outside forward range")
                targets.add(value)
                arg = value
            else:
                arg = f" {value}"
        decoded[at] = (op, arg)
        at = end
    lines = []
    for at, (op, arg) in decoded.items():
        if at in targets:
            lines.append(f"L{at:04x}:")
        if isinstance(arg, int):
            if arg not in decoded:
                raise FormatError(f"byte {at}: branch target {arg} is not an instruction start")
            arg = f" L{arg:04x}"
        lines.append(f"{op.name}{arg}")
    return "\n".join(lines) + "\n"


def c_header() -> str:
    if list(BY_CODE) != list(range(len(OPCODES))) or len(BY_NAME) != len(OPCODES):
        raise FormatError("opcodes must be contiguous with unique names and codes")
    enumerators = "".join(f"    BVM_OP_{op.name} = {op.code},\n" for op in OPCODES)
    literals = ",\n".join(f"    BVM_LITERAL_{name.upper()} = {tag}" for name, tag in TYPES.items())
    widths = ", ".join(str(op.width) for op in OPCODES)
    return (
        "/* Generated from spec/isa-v0.json by tools/bvm_asm.py. */\n"
        "#ifndef BVM_ISA_V0_H\n#define BVM_ISA_V0_H\n\n"
        f"enum {{\n{enumerators}    BVM_OP_COUNT = {len(OPCODES)}\n}};\n\n"
        f"enum {{\n{literals}\n}};\n\n"
        f"#define BVM_ISA_V0_WIDTHS {{ {widths} }}\n\n#endif\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("assemble", "disassemble"):
        sub = commands.add_parser(command)
        sub.add_argument("input", type=Path)
        sub.add_argument("output", type=Path)
        if command == "assemble":
            sub.add_argument("--c-include", action="store_true", help="emit C initializer elements")
    for command in ("generate-header", "check-header"):
        commands.add_parser(command)
    args = parser.parse_args()
    try:
        if args.command == "assemble":
            code = assemble(args.input.read_text(encoding="utf-8"))
            if args.c_include:
                lines = ["    " + ", ".join(f"0x{byte:02x}" for byte in code[i:i + 12]) + ","
                         for i in range(0, len(code), 12)]
                args.output.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
            else:
                args.output.write_bytes(code)
        elif args.command == "disassemble":
            args.output.write_bytes(disassemble(args.input.read_bytes()).encode("ascii"))
        else:
            header = ROOT / "core/bvm_isa_v0.h"
            expected = c_header().encode("ascii")
            if args.command == "generate-header":
                header.write_bytes(expected)
            elif header.read_bytes() != expected:
                raise FormatError(f"{header.name} is stale; run generate-header")
    except (OSError, UnicodeError, FormatError) as exc:
        print(f"bvm_asm: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
