"""Differential admission checks against the test-only portable-C adapter."""

from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if len(sys.argv) < 2:
    raise RuntimeError("expected path to bvm_admission_adapter")
ADAPTER = sys.argv[1]
sys.argv = [sys.argv[0]]
sys.path.insert(0, str(ROOT / "tools"))

from bvm_package import (  # noqa: E402
    AnalysisError, Effect, EntryContract, NativeContract, Outcome, Profile,
    Provisioning, Signature, Type, analyze,
)


def counter_fixture() -> bytes:
    return bytes.fromhex((ROOT / "spec/package-v1-counter.hex").read_text())


def typed_fixture() -> bytes:
    return bytes.fromhex((ROOT / "tests/fixtures/package-v1-typed.hex").read_text())


def named_only_fixture() -> bytes:
    return bytes.fromhex((ROOT / "spec/package-v1-named-only.hex").read_text())


def join_fixture(incompatible: bool) -> bytes:
    raw = bytearray(counter_fixture())
    raw[12] = 39
    raw[68] = 20
    raw[72] = 6
    raw[123] = 1 if incompatible else 2
    raw[128:129] = bytes.fromhex("04")
    raw.extend(bytes.fromhex("02 00 00 00"))
    return bytes(raw)


def bad_halt_fixture() -> bytes:
    raw = bytearray(bytes.fromhex(
        (ROOT / "spec/package-v1-named-only.hex").read_text()
    ))
    raw[12:14] = (7).to_bytes(2, "little")
    raw[54:56] = (7).to_bytes(2, "little")
    raw[56:58] = (1).to_bytes(2, "little")
    raw[58:60] = (2).to_bytes(2, "little")
    return bytes(raw[:63]) + bytes.fromhex("01 02 00 00 00 00 00")


def provision(**changes) -> Provisioning:
    values = dict(
        interface_id=0x1001,
        entries=(
            EntryContract(0, Profile.INLINE, Signature((), (Type.U32,)), 6),
            EntryContract(7, Profile.THREAD, Signature((Type.BOOL,), (Type.U32,)), 4),
        ),
        natives={300: NativeContract(
            300, Effect.INLINE_SAFE,
            Signature((Type.U32, Type.U32), (Type.U32,)))},
        grants=frozenset({300}), package_bytes=129, stack_cells=2,
        data_cells=1, binding_slots=1, verifier_scratch_bytes=76,
    )
    values.update(changes)
    return Provisioning(**values)


def typed_provision(**changes) -> Provisioning:
    values = dict(
        interface_id=0x1003,
        entries=(EntryContract(
            7, Profile.THREAD,
            Signature((Type.I32, Type.BOOL, Type.U32),
                      (Type.I32, Type.U32, Type.BOOL)), 2),),
        natives={
            300: NativeContract(
                300, Effect.NONBLOCKING,
                Signature((Type.BOOL, Type.U32), (Type.U32, Type.BOOL))),
            301: NativeContract(301, Effect.NONBLOCKING, Signature()),
        },
        grants=frozenset({300, 301}), package_bytes=91, stack_cells=3,
        data_cells=0, binding_slots=2, verifier_scratch_bytes=25,
    )
    values.update(changes)
    return Provisioning(**values)


def named_provision(**changes) -> Provisioning:
    values = dict(
        interface_id=0x1002,
        entries=(EntryContract(42, Profile.THREAD, Signature(), 1),),
        natives={}, grants=frozenset(), package_bytes=64, stack_cells=0,
        data_cells=0, binding_slots=0, verifier_scratch_bytes=6,
    )
    values.update(changes)
    return Provisioning(**values)


def changed(raw: bytes, offset: int, value: int) -> bytes:
    result = bytearray(raw)
    result[offset] = value
    return bytes(result)


def effect_variant(raw: bytes, effect: Effect, digest: str) -> bytes:
    result = bytearray(changed(raw, 88, effect))
    result[18:50] = bytes.fromhex(digest)
    return bytes(result)


class AdmissionConformanceTest(unittest.TestCase):
    def compare(self, name: str, raw: bytes, trusted: Provisioning,
                expected: Outcome) -> None:
        try:
            analyze(raw, trusted)
        except AnalysisError as error:
            python_outcome = error.outcome
        else:
            python_outcome = Outcome.ACCEPT
        self.assertEqual(python_outcome, expected, f"Python oracle: {name}")

        result = subprocess.run(
            [ADAPTER, name, raw.hex()], check=True, capture_output=True,
            text=True,
        )
        # C reserves a distinct CONFIGURATION enum before package outcomes.
        c_outcome = int(result.stdout.strip())
        c_expected = 0 if expected is Outcome.ACCEPT else int(expected) + 1
        self.assertEqual(c_outcome, c_expected, f"C adapter: {name}")
        self.assertEqual(c_outcome, 0 if python_outcome is Outcome.ACCEPT
                         else int(python_outcome) + 1, f"differential: {name}")

    def test_counter_admission_partitions(self):
        raw = counter_fixture()
        cases = (
            ("exact", raw, provision(), Outcome.ACCEPT),
            ("base", b"NOPE" + raw[4:], provision(), Outcome.FORMAT),
            ("base", raw[:4] + b"\0" + raw[5:], provision(), Outcome.VERSION),
            ("base", raw[:-1], provision(), Outcome.FORMAT),
            ("base", raw + b"\0", provision(), Outcome.PACKAGE_CAPACITY),
            ("base", changed(raw, 12, 0xFF), provision(), Outcome.FORMAT),
            ("base", changed(raw, 14, 0), provision(), Outcome.INTERFACE),
            ("descriptor-only", changed(raw, 91, Type.I32), provision(),
             Outcome.INTERFACE),
            ("fingerprint-only", changed(raw, 18, raw[18] ^ 1), provision(),
             Outcome.INTERFACE),
            ("signature", raw, provision(natives={
                300: NativeContract(300, Effect.INLINE_SAFE,
                                    Signature((Type.I32, Type.U32), (Type.U32,)))}),
             Outcome.INTERFACE),
            ("grant", raw, provision(grants=frozenset()), Outcome.CAPABILITY),
            ("data-short", raw, provision(data_cells=0), Outcome.DATA_CAPACITY),
            ("binding-short", raw, provision(binding_slots=0), Outcome.BINDING_CAPACITY),
            ("stack-short", raw, provision(stack_cells=1), Outcome.STACK_CAPACITY),
            ("fuel-short", raw, provision(entries=(
                EntryContract(0, Profile.INLINE, Signature((), (Type.U32,)), 5),
                EntryContract(7, Profile.THREAD,
                              Signature((Type.BOOL,), (Type.U32,)), 4),
            )), Outcome.FUEL_CAPACITY),
            ("scratch-short", raw, provision(verifier_scratch_bytes=75),
             Outcome.VERIFY_SCRATCH),
            ("base", changed(raw, 114, 10), provision(), Outcome.CONTROL_FLOW),
            ("base", changed(raw, 94, 3), provision(), Outcome.STACK_SHAPE),
            ("stack-claim", changed(raw, 56, 1), provision(), Outcome.STACK_CLAIM),
            ("fuel-claim", changed(raw, 58, 5), provision(), Outcome.FUEL_CLAIM),
            ("nonblocking", effect_variant(
                raw, Effect.NONBLOCKING,
                "c6b40c07e6c7684ede82c871c3ea3d7dd8363fa41d112be801a4143c9c59066c"),
             provision(natives={300: NativeContract(
                 300, Effect.NONBLOCKING,
                 Signature((Type.U32, Type.U32), (Type.U32,)))}), Outcome.PROFILE),
        )
        for name, package, trusted, expected in cases:
            with self.subTest(name=name, expected=expected.name):
                self.compare(name, package, trusted, expected)

    def test_structure_precedes_profile_and_results_repeat(self):
        raw = effect_variant(counter_fixture(), Effect.MAY_BLOCK,
            "23 bee9f2bc63f40e70f1ca2455e3e9881363378d644d373ce66d0501f8376bb4"
        )
        trusted = provision(natives={300: NativeContract(
            300, Effect.MAY_BLOCK,
            Signature((Type.U32, Type.U32), (Type.U32,)))})
        self.compare("may-block", raw, trusted, Outcome.PROFILE)
        malformed = changed(raw, 114, 10)
        self.compare("structural-first", malformed, trusted, Outcome.CONTROL_FLOW)

        first = subprocess.run([ADAPTER, "may-block", raw.hex()],
                              check=True, capture_output=True, text=True).stdout
        second = subprocess.run([ADAPTER, "may-block", raw.hex()],
                               check=True, capture_output=True, text=True).stdout
        self.assertEqual(first, second)

    def test_typed_native_order_and_independent_unused_effect(self):
        raw = typed_fixture()
        self.compare("typed", raw, typed_provision(), Outcome.ACCEPT)

        reversed_wire = bytearray(raw)
        reversed_wire[18:50] = bytes.fromhex(
            "54d24dee89b8819195975813a7939ef78e5e9e61f7dcf56f749ee78e21bdccdc"
        )
        reversed_wire[76:78] = bytes((Type.U32, Type.BOOL))
        reversed_provision = typed_provision(natives={
            300: NativeContract(
                300, Effect.NONBLOCKING,
                Signature((Type.U32, Type.BOOL), (Type.U32, Type.BOOL))),
            301: NativeContract(301, Effect.NONBLOCKING, Signature()),
        })
        self.compare("typed-reversed", bytes(reversed_wire), reversed_provision,
                     Outcome.STACK_SHAPE)

        unused_blocking = bytearray(raw)
        unused_blocking[18:50] = bytes.fromhex(
            "a835c2c21c063b7480e0122d275e0b0f4af8521aa22f4dcd9c87731831a9f48b"
        )
        unused_blocking[84] = Effect.MAY_BLOCK
        blocking_provision = typed_provision(natives={
            300: typed_provision().natives[300],
            301: NativeContract(301, Effect.MAY_BLOCK, Signature()),
        })
        self.compare("unused-may-block", bytes(unused_blocking),
                     blocking_provision, Outcome.PROFILE)
        self.compare("typed-stack-short", raw, typed_provision(stack_cells=2),
                     Outcome.STACK_CAPACITY)
        self.compare("typed-scratch-short", raw,
                     typed_provision(verifier_scratch_bytes=24),
                     Outcome.VERIFY_SCRATCH)
        self.compare("typed-package-short", raw,
                     typed_provision(package_bytes=90),
                     Outcome.PACKAGE_CAPACITY)

    def test_incompatible_join_is_distinct_from_bad_halt(self):
        join_provision = provision(
            package_bytes=133, stack_cells=2,
            entries=(
                EntryContract(0, Profile.INLINE, Signature((), (Type.U32,)), 6),
                EntryContract(7, Profile.THREAD,
                              Signature((Type.BOOL,), (Type.U32,)), 6),
            ),
        )
        self.compare("join-valid", join_fixture(False), join_provision,
                     Outcome.ACCEPT)
        self.compare("join", join_fixture(True), join_provision,
                     Outcome.STACK_SHAPE)
        self.compare("halt-shape", bad_halt_fixture(), named_provision(
            entries=(EntryContract(42, Profile.THREAD, Signature(), 2),),
            package_bytes=70, stack_cells=1, verifier_scratch_bytes=25),
                     Outcome.STACK_SHAPE)

    def test_named_only_scratch_boundary(self):
        raw = named_only_fixture()
        self.compare("named-scratch-short", raw,
                     named_provision(verifier_scratch_bytes=5),
                     Outcome.VERIFY_SCRATCH)
        self.compare("named-exact", raw, named_provision(), Outcome.ACCEPT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
