"""Independent wire fixtures for generated machine authority/resource rejection."""
from pathlib import Path
import sys

from make_vm_fixtures import package, U32, I32


fixtures = {
    "allowed_native": package([(1, bytes.fromhex("07 00 00 00"), 1, 2, 0, U32, U32)],
                              [], [(17, 0, U32, U32)], interface=9100),
    "missing_native": package([(1, bytes.fromhex("07 00 00 00"), 1, 2, 0, U32, U32)],
                              [], [(19, 0, U32, U32)], interface=9100),
    "mismatched_native": package([(1, bytes.fromhex("07 00 00 00"), 1, 2, 0, U32, U32)],
                                 [], [(17, 2, U32, U32)], interface=9100),
    "wrong_interface": package([(1, b"\x00", 1, 1, 0, U32, U32)],
                               [], [], interface=9101),
    "wrong_return": package([(1, bytes.fromhex("04 01 01 01 00 00 00 00"),
                              1, 3, 0, U32, I32)], [], [], interface=9100),
    "too_much_data": package([(1, b"\x00", 1, 1, 0, U32, U32)],
                             [(2, 0)] * 9, [], interface=9100),
    "malformed": b"not a package",
}

with Path(sys.argv[1]).open("w", encoding="ascii") as out:
    for name, wire in fixtures.items():
        out.write(f"static const uint8_t {name}[] = {{"
                  + ", ".join(f"0x{byte:02x}" for byte in wire) + "};\n")
