"""Independent wire and frontend partitions for the conservative msleep contract."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest

from tools import bvm_package as p
from frontends.lizp.trait_build import build_trait, compile_trait_behavior, read_trait
from frontends.lizp.vm_build import build_vm, machine_resources, read_machine


ID = 0x5A4D0001
SLEEP = p.SleepContract(ID, 1000, 3000)
SIG = p.Signature((p.Type.U32,), (p.Type.U32,))
NATIVE = p.NativeContract(ID, p.Effect.MAY_BLOCK,
                          p.Signature((p.Type.I32,), (p.Type.I32,)))
TRAIT = """(vm-trait sleepy :id 9200 :input u32 :result u32
 :libraries (zephyr)
 :msleep (:id 1514995713 :max-call-ms 1000 :max-invocation-ms 3000))"""
WARNING = ("`zephyr.msleep` suspends the calling thread; the VM remains busy until the "
           "invocation returns. The caller must serialize VM use.")


def digest(version=2, sleep=SLEEP, imports=(), entry=1, profile=0):
    # Deliberately independent of the production fingerprint implementation.
    projection = (f"BVM-IFACE-v{version}\0".encode() + b"\0" +
                  struct.pack("<IHIBBBBBH", 9200, 1, entry, profile, 1, 1, 2, 2,
                              len(imports)))
    for native in imports:
        projection += struct.pack("<IBBB", native.id, native.effects,
                                  len(native.signature.args), len(native.signature.results))
        projection += bytes(native.signature.args + native.signature.results)
    if version == 2:
        projection += struct.pack("<III", sleep.sleep_native_id,
                                  sleep.max_call_ms, sleep.max_invocation_ms)
    return hashlib.sha256(projection).digest()


def wire(code=b"\0", *, version=2, sleep=SLEEP, imports=(), stack=1, fuel=1,
         entry=1, profile=0):
    meta = struct.pack("<IHHHBBBBB", entry, len(code), stack, fuel, profile, 1, 1, 2, 2)
    for native in imports:
        meta += struct.pack("<IBBB", native.id, native.effects,
                            len(native.signature.args), len(native.signature.results))
        meta += bytes(native.signature.args + native.signature.results)
    return (b"BVMP" + bytes((version, 0)) + struct.pack("<HHHHI", 1, 0, len(imports),
            len(code), 9200) + digest(version, sleep, imports, entry, profile) + meta + code)


def provision(natives=(NATIVE,)):
    return p.Provisioning(9200, (p.EntryContract(1, p.Profile.THREAD, SIG, 65535),),
                          {n.id: n for n in natives}, frozenset(), 200000, 32, 32, 32,
                          2000000)


def calls(count, ordinal=0):
    # Keep the u32 entry input as a lower prefix; each call consumes/returns i32.
    return (b"\x01\x01\x01\0\0\0\x07" + struct.pack("<H", ordinal) + b"\x04") * count + b"\0"


class SleepWireTests(unittest.TestCase):
    def outcome(self, outcome, data, *, sleep=SLEEP, config=None, general=False):
        with self.assertRaises(p.AnalysisError) as error:
            if general:
                p.analyze(data, config or provision())
            else:
                p.analyze_fixed(data, config or provision(), sleep=sleep)
        self.assertEqual(error.exception.outcome, outcome)

    def test_independent_echo_and_version_digest_domains(self):
        self.assertEqual(digest().hex(),
                         "61bb11cf90cc1ab8d81801d69d595bee8009857d2cd88805a875fc2d00686e37")
        self.assertEqual(digest(1).hex(),
                         "a2c69de4dcc5b012617798e7dea5f5e5cc0f1f9477f5a16465da4bc77ec74bf8")
        self.assertEqual(len(wire()), 66)
        self.assertEqual(p.analyze_fixed(wire(), provision(), sleep=SLEEP).sleep_calls, 0)
        self.assertEqual(p.analyze(wire(version=1), provision()).fingerprint, digest(1))
        for general, sleep in ((True, SLEEP), (False, None)):
            self.outcome(p.Outcome.VERSION, wire(), general=general, sleep=sleep)
        changed = bytearray(wire(version=1))
        changed[4] = 2
        self.outcome(p.Outcome.INTERFACE, bytes(changed))
        for sleep in (replace(SLEEP, max_call_ms=999),
                      replace(SLEEP, max_invocation_ms=3001)):
            self.outcome(p.Outcome.INTERFACE, wire(), sleep=sleep)
            p.analyze_fixed(wire(sleep=sleep), provision(), sleep=sleep)
        entry = p.EntryContract(1, p.Profile.THREAD, SIG, 1)
        self.assertEqual(p.interface_fingerprint(9200, (entry,), (), package_version=2,
                                               sleep=SLEEP), digest())
        for version in (True, False, 0, 3, 2.0):
            with self.assertRaises(ValueError):
                p.interface_fingerprint(9200, (entry,), (), package_version=version, sleep=SLEEP)

    def test_reservation_boundaries_and_import_ordinals(self):
        for sleep, accepted, rejected in ((SLEEP, (0, 1, 3), (4,)),
                (p.SleepContract(ID, 1, 0xFFFFFFFF), (0, 100), ()),
                (p.SleepContract(ID, 0x7FFFFFFF, 0xFFFFFFFF), (2,), (3,))):
            for count in accepted + rejected:
                data = wire(calls(count), sleep=sleep, imports=(NATIVE,),
                            stack=2 if count else 1, fuel=3 * count + 1)
                if count in rejected:
                    self.outcome(p.Outcome.PROFILE, data, sleep=sleep)
                else:
                    result = p.analyze_fixed(data, provision(), sleep=sleep)
                    self.assertEqual(result.sleep_calls, count)
                    self.assertEqual(result.sleep_reservation_ms, count * sleep.max_call_ms)
        other = p.NativeContract(1, p.Effect.NONBLOCKING, p.Signature())
        result = p.analyze_fixed(wire(b"\x07\0\0" + calls(1, 1),
                                      imports=(other, NATIVE), stack=2, fuel=5),
                                 provision((other, NATIVE)), sleep=SLEEP)
        self.assertEqual(result.sleep_calls, 1)

    def test_exclusive_branches_count_both_sides(self):
        # PUSH bool; JZ else; one call; JMP halt; else one call; HALT.
        code = b"\x01\0\x01\0\0\0\x06\x16\0" + calls(1)[:-1] + b"\x05\x20\0" + calls(1)
        self.assertEqual(len(code), 33)
        self.outcome(p.Outcome.PROFILE,
                     wire(code, sleep=replace(SLEEP, max_invocation_ms=1000),
                          imports=(NATIVE,), stack=2, fuel=7),
                     sleep=replace(SLEEP, max_invocation_ms=1000))
        result = p.analyze_fixed(wire(code, imports=(NATIVE,), stack=2, fuel=7),
                                 provision(), sleep=SLEEP)
        self.assertEqual((result.sleep_calls, result.sleep_reservation_ms), (2, 2000))

    def test_authority_and_error_precedence(self):
        for sleep in (replace(SLEEP, sleep_native_id=17), replace(SLEEP, max_call_ms=0),
                      replace(SLEEP, max_call_ms=True), replace(SLEEP, max_call_ms=0x80000000),
                      replace(SLEEP, max_invocation_ms=999),
                      replace(SLEEP, max_invocation_ms=0x100000000)):
            with self.assertRaises(p.ConfigurationError):
                p.analyze_fixed(b"", provision(), sleep=sleep)
        with self.assertRaises(p.ConfigurationError):
            p.analyze_fixed(b"", provision(()), sleep=SLEEP)
        self.outcome(p.Outcome.PROFILE, wire(version=1, imports=(NATIVE,)))
        other = p.NativeContract(1, p.Effect.MAY_BLOCK, p.Signature())
        self.outcome(p.Outcome.PROFILE, wire(imports=(other,)),
                     config=provision((NATIVE, other)))
        self.outcome(p.Outcome.PROFILE, wire(entry=2))
        self.outcome(p.Outcome.PROFILE, wire(profile=1))
        corrupt = bytearray(wire(calls(4), imports=(NATIVE,), stack=2, fuel=17))
        corrupt[18] ^= 1
        self.outcome(p.Outcome.INTERFACE, bytes(corrupt))
        self.outcome(p.Outcome.CONTROL_FLOW,
                     wire(b"\x05\0\0" + calls(4), imports=(NATIVE,), stack=2, fuel=18))
        self.outcome(p.Outcome.FORMAT, wire() + b"\0")
        corrupt = bytearray(wire())
        corrupt[5] = 1
        self.outcome(p.Outcome.VERSION, bytes(corrupt))
        corrupt = bytearray(wire(imports=(NATIVE,)))
        corrupt[69] = 3
        self.outcome(p.Outcome.FORMAT, bytes(corrupt))

    def test_fixed_v1_wire_identity_profile_and_precedence(self):
        for sleep in (None, SLEEP):
            with self.subTest(sleep=sleep):
                result = p.analyze_fixed(wire(version=1, entry=2), provision(), sleep=sleep)
                self.assertEqual(result.entries[0].id, 2)
                self.outcome(p.Outcome.PROFILE, wire(version=1, profile=1), sleep=sleep)
                self.outcome(p.Outcome.CODE, wire(b"\xff", version=1, profile=1), sleep=sleep)
                inline = replace(provision(), entries=(
                    p.EntryContract(1, p.Profile.INLINE, SIG, 65535),))
                self.outcome(p.Outcome.PROFILE, wire(version=1, profile=1),
                             config=inline, sleep=sleep)
        # The general API continues to use its exact expected entry contract.
        self.outcome(p.Outcome.INTERFACE, wire(version=1, entry=2), general=True)
        self.outcome(p.Outcome.INTERFACE, wire(version=1, profile=1), general=True)
        inline = replace(provision(), entries=(
            p.EntryContract(1, p.Profile.INLINE, SIG, 65535),))
        self.assertEqual(p.analyze(wire(version=1, profile=1), inline).entries[0].id, 1)

    def test_general_v1_many_thread_entries(self):
        entries = tuple(p.EntryContract(i, p.Profile.THREAD, p.Signature(), 1)
                        for i in range(1, 2001))
        fingerprint = p.interface_fingerprint(9200, entries, ())
        metadata = b"".join(struct.pack("<IHHHBBB", e.id, 1, 0, 1, 0, 0, 0)
                            for e in entries)
        package = (b"BVMP\x01\0" + struct.pack("<HHHHI", len(entries), 0, 0,
                   len(entries), 9200) + fingerprint + metadata + b"\0" * len(entries))
        config = replace(provision(()), entries=entries)
        result = p.analyze(package, config)
        self.assertEqual(len(result.entries), len(entries))
        self.assertTrue(all(e.fuel == 1 for e in result.entries))


class SleepFrontendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trait = self.root / "trait.lizp"
        self.source = self.root / "policy.lizp"
        self.machine = self.root / "machine.lizp"
        self.trait.write_text(TRAIT)

    def compile(self, body="(z.msleep 1) n", *, version="2", prelude="(import zephyr as z)",
                tier="builtins"):
        option = f":package-version {version}" if version else ""
        self.source.write_text(f"{prelude}\n(behavior step :requires sleepy :input n {option}\n {body})")
        return compile_trait_behavior(self.source, read_trait(self.trait), tier=tier)

    def test_warning_and_standalone_preload_parity(self):
        compiled, warnings = self.compile("(z.msleep 0) (z.msleep 1001) n")
        self.assertEqual(compiled.data[4], 2)
        self.assertEqual((compiled.report.sleep_calls, compiled.report.sleep_reservation_ms), (2, 2000))
        self.assertEqual(len(warnings), 2)
        self.assertEqual([(w.code, w.message) for w in warnings],
                         [("W_ZEPHYR_MSLEEP", WARNING)] * 2)
        self.assertEqual([w.span.column for w in warnings], [2, 15])
        self.assertTrue(all(w.span.source == str(self.source) and w.span.line == 3 for w in warnings))
        self.machine.write_text("(vm demo :implements sleepy :allow-msleep t :preload step)")
        machine = read_machine(self.machine, trait_path=self.trait, behavior_source=self.source)
        self.assertEqual(machine.preload, compiled)
        self.assertEqual([str(w) for w in machine.warnings], [str(w) for w in warnings])
        self.assertEqual(machine_resources(machine)["msleep"], {
            "sleep_native_id": ID, "max_call_ms": 1000, "max_invocation_ms": 3000,
            "sleep_calls": 2, "reservation_ms": 2000})
        output = self.root / "package"
        build_trait(self.source, output, trait_path=self.trait)
        report = json.loads((output / "resources.json").read_text())
        self.assertEqual(report["msleep"]["reservation_ms"], 2000)
        build_vm(self.machine, self.root / "generated", declarations="api.h",
                 trait_path=self.trait, behavior_source=self.source)
        generated = (self.root / "generated/bvm_machine_demo.c").read_text()
        self.assertIn(".msleep = &bvm_machine_demo_msleep", generated)
        self.assertIn("(void *)&bvm_machine_demo_msleep", generated)
        self.assertIn("bvm_zephyr_init(", generated)
        self.assertNotIn("private_provision", generated)
        with self.assertRaisesRegex(ValueError, "policy.lizp:3:.*reservation exceeds"):
            self.compile("(z.msleep 1) (z.msleep 1) (z.msleep 1) (z.msleep 1) n")

    def test_explicit_versions_and_v1_byte_parity(self):
        default, warnings = self.compile("n", version="")
        explicit, _ = self.compile("n", version="1")
        self.assertEqual(default, explicit)
        self.assertEqual(default.data[4], 1)
        self.assertEqual(warnings, ())
        self.trait.write_text("(vm-trait sleepy :id 9200 :input u32 :result u32)")
        no_authority, _ = self.compile("n", version="", prelude="")
        self.assertEqual(no_authority, default)
        with self.assertRaisesRegex(ValueError, "requires an msleep-enabled trait"):
            self.compile("n", prelude="")
        self.trait.write_text(TRAIT)
        for version in ("", "1"):
            with self.assertRaisesRegex(ValueError, "package v1"):
                self.compile(version=version)
        for version in ("t", "nil", "0", "3", "2.0", "two", "2 :package-version 2"):
            with self.assertRaises(ValueError):
                self.compile("n", version=version)
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.compile(prelude="")

    def test_trait_and_machine_opt_in_validation(self):
        for text in (TRAIT.replace(":libraries (zephyr)", ""),
                     TRAIT.replace(" :msleep (:id 1514995713 :max-call-ms 1000 :max-invocation-ms 3000)", ""),
                     TRAIT.replace("1514995713", "17"), TRAIT.replace("1000", "0"),
                     TRAIT.replace("1000", "2147483648"), TRAIT.replace("3000", "999"),
                     TRAIT.replace("3000", "4294967296"), TRAIT.replace("1000", "t"),
                     TRAIT.replace(":id 1514995713", ":id 1514995713 :id 1514995713"),
                     TRAIT.replace(":id 1514995713", ":unknown 1514995713"),
                     TRAIT.replace(":id 1514995713", ""),
                     TRAIT.replace("(zephyr)", "(zephyr zephyr)")):
            self.trait.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_trait(self.trait)
        self.trait.write_text(TRAIT)
        self.compile("n")
        for option in ("", ":allow-msleep nil", ":allow-msleep true", ":allow-msleep 1",
                       ":allow-msleep t :allow-msleep t"):
            self.machine.write_text(f"(vm demo :implements sleepy {option} :preload step)")
            with self.subTest(option=option), self.assertRaises(ValueError):
                read_machine(self.machine, trait_path=self.trait, behavior_source=self.source)
        self.machine.write_text("""(vm demo :implements sleepy :allow-msleep t
            :stack-cells 2 :data-cells 1 :binding-slots 1 :scratch-bytes 1000
            :package-bytes 1000 :fuel 100)""")
        self.assertIsNone(read_machine(self.machine, trait_path=self.trait).preload)
        self.trait.write_text("(vm-trait sleepy :id 9200 :input u32 :result u32)")
        with self.assertRaises(ValueError):
            read_machine(self.machine, trait_path=self.trait)

    def test_macro_inline_unused_and_eliminated_warning_origins(self):
        compiled, warnings = self.compile(
            "(defun pause () (z.msleep 1)) (defun unused () (z.msleep 2)) "
            "(pause) (pause) (if nil (z.msleep 3) 0) n")
        # The current emitter retains both constant-if arms. Do not optimize
        # solely to suppress a warning: all three emitted calls reserve/warn.
        self.assertEqual(compiled.report.sleep_calls, 3)
        self.assertEqual(len(warnings), 3)
        self.assertEqual(warnings[0].span, warnings[1].span)
        compiled, warnings = self.compile("(pause) n", prelude="""(import zephyr as z)
            (defmacro pause () `(z.msleep 1))""", tier="templates")
        self.assertEqual(compiled.report.sleep_calls, 1)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].span.line, 4)
        self.assertTrue(warnings[0].trace)

    def test_retained_and_created_macro_warning_locations_and_preload_parity(self):
        cases = (
            # Built-in wrappers retain explicit call locations.
            ("(when t\n   (z.msleep 1)\n   (z.msleep 2) nil) n",
             "(import zephyr as z)", "builtins", ((4, 4), (5, 4))),
            # Unquoted arguments retain their source-written call locations.
            ("(wrap\n   (z.msleep 1)) n",
             "(import zephyr as z)\n(defmacro wrap (x) `(progn ,x))",
             "templates", ((5, 4),)),
            # A generated call uses the immediate source macro invocation,
            # not the surrounding built-in wrapper.
            ("(when t\n   (pause) nil) n",
             "(import zephyr as z)\n(defmacro pause () `(z.msleep 1))",
             "templates", ((5, 4),)),
            # A template-created macro call resolves back to its source invocation.
            ("(outer) n",
             "(import zephyr as z)\n(defmacro pause () `(z.msleep 1))\n"
             "(defmacro outer () `(pause))",
             "templates", ((5, 2),)),
            # Programmable list creation has the same origin rule.
            ("(pause) n", "(import zephyr as z)\n"
             "(defmacro pause () (list 'z.msleep 1))", "programmable", ((4, 2),)),
        )
        for body, prelude, tier, expected in cases:
            with self.subTest(body=body, tier=tier):
                compiled, warnings = self.compile(body, prelude=prelude, tier=tier)
                self.assertEqual(tuple((w.span.line, w.span.column) for w in warnings), expected)
                self.assertEqual(compiled.report.sleep_calls, len(expected))
                self.assertTrue(all(w.span not in w.trace for w in warnings))
                self.assertTrue(all(w.code == "W_ZEPHYR_MSLEEP" and w.message == WARNING
                                    for w in warnings))
                self.machine.write_text("(vm demo :implements sleepy :allow-msleep t :preload step)")
                machine = read_machine(self.machine, trait_path=self.trait,
                                       behavior_source=self.source, tier=tier)
                self.assertEqual(machine.preload, compiled)
                self.assertEqual([str(w) for w in machine.warnings], [str(w) for w in warnings])
        compiled, warnings = self.compile("(dotimes (i 0) (z.msleep 1)) n")
        self.assertEqual((compiled.report.sleep_calls, warnings), (0, ()))

    def test_v2_does_not_authorize_unrelated_blocking_native(self):
        native = """(defnative app.wait :id 17 :args (i32) :returns i32
            :effects may-block :binding frame :c-function application_wait)"""
        self.trait.write_text(TRAIT[:-1] + native + ")")
        with self.assertRaisesRegex(ValueError,
                                    "native app.wait is not permitted for THREAD package v2 entry"):
            self.compile("(app.wait 1) n")

    def test_legacy_names_ids_and_library_collisions(self):
        manual = """(defnative zephyr.msleep :id 1514995713 :args (i32) :returns i32
            :effects nonblocking :binding frame :c-function application_sleep)"""
        self.trait.write_text(f"(vm-trait sleepy :id 9200 :input u32 :result u32 {manual})")
        compiled, warnings = self.compile("(zephyr.msleep 1) n", version="", prelude="")
        self.assertEqual((compiled.data[4], warnings), (1, ()))
        for native in (manual, manual.replace("zephyr.msleep", "app.sleep"),
                       manual.replace("zephyr.msleep", "app.sleep").replace("1514995713", "17")
                             .replace("application_sleep", "bvm_zephyr_msleep")):
            self.trait.write_text(TRAIT[:-1] + native + ")")
            with self.assertRaisesRegex(ValueError, "conflict"):
                read_trait(self.trait)


if __name__ == "__main__":
    unittest.main()
