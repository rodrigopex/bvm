from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bvm_asm import FormatError, assemble, disassemble  # noqa: E402


class AssemblerTest(unittest.TestCase):
    def test_wire_and_round_trip(self):
        source = """; all opcodes
            PUSH bool false
            JZ end
            PUSH i32 -2147483648
            STORE 0x1234
            LOAD 0x1234
            DROP
            PUSH u32 0x89abcdef
            NATIVE 0xffff
            JMP end
            end:
            HALT
        """
        # Both branches land on the same HALT at decimal offset 34.
        expected = bytes.fromhex(
            "01 00 00 00 00 00 06 22 00 01 01 00 00 00 80 03 34 12 "
            "02 34 12 04 01 02 ef cd ab 89 07 ff ff 05 22 00 00"
        )
        canonical = ("PUSH bool 0\nJZ L0022\nPUSH i32 -2147483648\nSTORE 4660\n"
                     "LOAD 4660\nDROP\nPUSH u32 2309737967\nNATIVE 65535\n"
                     "JMP L0022\nL0022:\nHALT\n")
        self.assertEqual(assemble(source), expected)
        self.assertEqual(disassemble(expected), canonical)
        self.assertEqual(assemble(canonical), expected)

    def test_scalar_limits(self):
        source = "PUSH bool true\nPUSH i32 +2147483647\nPUSH u32 4294967295\nHALT\n"
        code = bytes.fromhex("01 00 01 00 00 00 01 01 ff ff ff 7f 01 02 ff ff ff ff 00")
        self.assertEqual(assemble(source), code)
        self.assertEqual(assemble(disassemble(code)), code)

    def test_invalid_source(self):
        for source in (
            "", "UNKNOWN", "HALT 0", "LOAD", "LOAD 65536", "STORE -1", "NATIVE 1_0",
            "PUSH bool 2", "PUSH bool True", "PUSH f32 0", "PUSH i32 2147483648",
            "PUSH i32 -2147483649", "PUSH u32 -1", "PUSH u32 4294967296",
            "PUSH u32 " + "9" * 5000, "JMP missing", "JMP 3", "JMP end\nend:",
            "x:\nDROP\nJMP x", "x:\nJMP x", "x:\nx:\nHALT", "a-b:\nHALT", "x: HALT",
        ):
            with self.subTest(source=source[:80]), self.assertRaises(FormatError):
                assemble(source)

    def test_invalid_bytes(self):
        for wire in ("", "ff", "01 00 00 00 00", "01 03 00 00 00 00", "01 00 02 00 00 00",
                     "02 00", "03 00", "07 00", "05 00 00 00", "05 04 00 00",
                     "05 04 00 02 00 00 00", "06 03 00 05 02 00 00"):
            with self.subTest(wire=wire), self.assertRaises(FormatError):
                disassemble(bytes.fromhex(wire))

    def test_disassembly_checks_untaken_branch_targets(self):
        # Unlike execution, wire validation checks the target even after PUSH bool true.
        code = bytes.fromhex("01 00 01 00 00 00 06 0a 00 01 02 07 00 00 00 00")
        with self.assertRaisesRegex(FormatError, "branch target 10 is not an instruction start"):
            disassemble(code)

    def test_program_and_branch_maximum(self):
        source = "JMP end\n" + "HALT\n" * (65535 - 4) + "end:\nHALT\n"
        code = assemble(source)
        self.assertEqual(len(code), 65535)
        self.assertEqual(code[:3], b"\x05\xfe\xff")
        self.assertEqual(assemble(disassemble(code)), code)
        with self.assertRaises(FormatError):
            assemble(source + "HALT\n")
        with self.assertRaises(FormatError):
            disassemble(code + b"\x00")


if __name__ == "__main__":
    unittest.main()
