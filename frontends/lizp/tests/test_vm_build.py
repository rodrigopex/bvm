import json
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from frontends.lizp.cli import main
from frontends.lizp.reader import Diagnostic
from frontends.lizp.vm_build import LIMITS, build_vm, read_machine
from frontends.lizp.trait_build import compile_trait_behavior, read_trait


NATIVE = """(defnative math.step :id 17 :args (u32) :returns u32
 :c-function machine_step :effects nonblocking :binding adapter)"""
BOUNDS = """:stack-cells 4 :data-cells 8 :binding-slots 1
 :scratch-bytes 512 :package-bytes 512 :fuel 64"""
TRAIT = f"(vm-trait counter :id 9100 :input u32 :result u32 {NATIVE})"
SOURCE = "(behavior once :requires counter :input x (math.step x))"
MACHINE = f"(vm demo :implements counter :preload once {BOUNDS})"


class MachineBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "machine.lizp"
        self.source.write_text(MACHINE)
        self.trait = self.root / "trait.lizp"
        self.trait.write_text(TRAIT)
        self.policy = self.root / "policy.lizp"
        self.policy.write_text(SOURCE)

    def machine(self):
        return read_machine(self.source, trait_path=self.trait, behavior_source=self.policy)

    def compile(self, text):
        self.policy.write_text(text)
        return compile_trait_behavior(self.policy, read_trait(self.trait))

    def tearDown(self):
        self.temp.cleanup()

    def test_preload_inference_and_explicit_limits(self):
        self.source.write_text(MACHINE.replace(BOUNDS, ""))
        machine = self.machine()
        self.assertEqual(machine.limits[":package-bytes"], len(machine.preload.data))
        self.assertEqual(machine.limits[":data-cells"], machine.preload.report.data_cells)
        self.source.write_text(MACHINE)
        self.assertEqual(self.machine().limits[":package-bytes"], 512)
        self.source.write_text(MACHINE.replace(":package-bytes 512", ":package-bytes 66"))
        with self.assertRaisesRegex(ValueError, "does not fit preload"):
            self.machine()

    def test_empty_requires_all_resource_dimensions(self):
        empty = f"(vm demo :implements counter {BOUNDS})"
        self.source.write_text(empty)
        self.assertIsNone(read_machine(self.source, trait_path=self.trait).preload)
        for key in LIMITS:
            with self.subTest(key=key):
                self.source.write_text(empty.replace(
                    f"{key} {read_machine_text_limit(key)}", ""))
                with self.assertRaisesRegex(ValueError, "empty VM requires explicit"):
                    read_machine(self.source, trait_path=self.trait)

    def test_sealed_requires_preload(self):
        self.source.write_text(MACHINE[:-1] + " :sealed t)")
        self.assertTrue(self.machine().sealed)
        self.source.write_text(f"(vm demo :implements counter {BOUNDS} :sealed t)")
        with self.assertRaisesRegex(ValueError, "sealed VM requires a preload"):
            read_machine(self.source, trait_path=self.trait)

    def test_deterministic_c_and_package_cli(self):
        first, second = self.root / "first", self.root / "second"
        for output in (first, second):
            self.assertEqual(main([str(self.source), "--emit", "vm", "--declarations", "api.h",
                                   "--trait", str(self.trait), "--behavior-source", str(self.policy),
                                   "--out-dir", str(output)]), 0)
        self.assertEqual({p.name: p.read_bytes() for p in first.iterdir()},
                         {p.name: p.read_bytes() for p in second.iterdir()})
        generated = (first / "bvm_machine_demo.c").read_text()
        self.assertIn("static const struct bvm_native_authority bvm_manifest_natives", generated)
        self.assertIn("bvm_manifest_adapter_17", generated)
        self.assertIn(".sealed = false", generated)
        self.assertNotIn("bvm_manifest_entries", generated)
        self.assertIn("capacities", json.loads((first / "vm_resources.json").read_text()))
        replacement = self.root / "replacement.lizp"
        replacement.write_text("(behavior identity :requires counter :input x x)")
        for output in (first, second):
            self.assertEqual(main([str(replacement), "--emit", "package", "--trait",
                                   str(self.trait), "--out-dir", str(output)]), 0)
        self.assertEqual((first / "package.bvmp").read_bytes(),
                         (second / "package.bvmp").read_bytes())

    def test_bad_machine_declarations(self):
        mutations = (
            (":stack-cells 4", ":stack-cells 0", "must be"),
            (":fuel 64", ":fuel 0", "must be"),
        )
        for old, new, diagnostic in mutations:
            if old not in MACHINE:
                continue
            with self.subTest(new=new):
                self.source.write_text(MACHINE.replace(old, new))
                with self.assertRaisesRegex(ValueError, diagnostic):
                    self.machine()
        for suffix in (":sealed yes", ":input u32", ":unknown 4", "(native x)", "(grant 17)"):
            self.source.write_text(MACHINE[:-1] + " " + suffix + ")")
            with self.assertRaises(ValueError):
                self.machine()

    def test_behaviors_cannot_redeclare_contract(self):
        for text in ("nil", "(other.step x)", "(defentry public () x) x",
                     "(interface 9100) x", NATIVE + " x"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    self.compile(f"(behavior once :requires counter :input x {text})")

    def test_private_declarations_and_imports(self):
        self.compile("""(import math)
          (behavior once :requires counter :input x (defvar count 4 :type u32)
           (defun step ((v u32)) :returns u32 (math.step v))
           (setf count (step x)) count)""")

    def test_every_explicit_limit_must_fit_preload(self):
        self.source.write_text(MACHINE.replace(BOUNDS, ""))
        inferred = self.machine().limits
        for key, requirement in inferred.items():
            with self.subTest(key=key):
                self.source.write_text(MACHINE.replace(BOUNDS, f"{key} {requirement - 1}"))
                with self.assertRaises(ValueError):
                    self.machine()

    def test_zero_storage_and_exact_exposure(self):
        text = "(vm tiny :implements counter :preload once)"
        self.source.write_text(text)
        self.trait.write_text("(vm-trait counter :id 2 :input u32 :result u32)")
        self.policy.write_text("(behavior once :requires counter :input x x)")
        build_vm(self.source, self.root / "out", declarations="api.h",
                 trait_path=self.trait, behavior_source=self.policy)
        generated = (self.root / "out" / "bvm_machine_tiny.c").read_text()
        self.assertIn(".bindings = {NULL, NULL}", generated)
        self.assertIn(".natives = NULL", generated)
        self.assertNotIn("[0]", generated)
        self.source.write_text(MACHINE)
        unused = NATIVE.replace("math.step", "extra.step").replace(":id 17", ":id 3")
        self.trait.write_text(TRAIT.replace(NATIVE, NATIVE + unused))
        self.policy.write_text(SOURCE)
        machine = self.machine()
        self.assertEqual({row.native.id for row in machine.manifest.natives}, {3, 17})
        self.assertEqual(machine.preload.report.binding_slots, 1)

    def test_native_declaration_order_keeps_ids_and_package(self):
        extra = NATIVE.replace("math.step", "other.step").replace(":id 17", ":id 3")
        self.trait.write_text(TRAIT.replace(NATIVE, NATIVE + extra))
        first = self.machine()
        self.trait.write_text(TRAIT.replace(NATIVE, extra + NATIVE))
        second = self.machine()
        self.assertEqual(first.preload.data, second.preload.data)

    def test_original_native_body_warning_and_macro_locations(self):
        native = NATIVE.replace(":id 17", "").replace("\n", " ")
        self.trait.write_text(f"(vm-trait counter :id 2 :input u32 :result u32 {native})")
        with self.assertRaises(Diagnostic) as error:
            self.machine()
        self.assertEqual(error.exception.span.line, 1)
        self.assertEqual(error.exception.span.column, self.trait.read_text().index("(defnative") + 1)
        self.trait.write_text(TRAIT)
        for text, column in (("(behavior once :requires counter :input x missing)", 43),
                             ("(behavior once :requires counter :input x\n    missing)", 5)):
            with self.assertRaisesRegex(ValueError, f":{text.count(chr(10)) + 1}:{column}: "
                                        "unknown or unexposed name: missing"):
                self.compile(text)
        _, warnings = self.compile("(behavior once :requires counter :input x (u32 -1))")
        self.assertEqual((warnings[0].span.line, warnings[0].span.column), (1, 43))
        text = "(defmacro bad () `missing)\n(behavior once :requires counter :input x (bad))"
        self.policy.write_text(text)
        with self.assertRaises(ValueError) as error:
            compile_trait_behavior(self.policy, read_trait(self.trait), tier="templates")
        message = str(error.exception)
        self.assertIn(f":1:{text.index('missing') + 1}: unknown or unexposed name: missing",
                      message)
        self.assertIn("expanded from", message)
        self.assertIn(":2:43", message)

    def test_private_names_do_not_collide_with_internal_entry(self):
        for body in ("(defvar machine_run 3 :type u32) machine_run",
                     "(defun machine_run ((v u32)) :returns u32 v) (machine_run x)",
                     "(defvar machine_run 3 :type u32)"
                     " (defvar machine_run_1 4 :type u32) machine_run_1"):
            with self.subTest(body=body):
                compiled, _ = self.compile(f"(behavior once :requires counter :input x {body})")
                self.assertEqual(len(compiled.report.entries), 1)
                self.assertEqual(compiled.data, self.machine().preload.data)

    def test_each_preload_dimension_at_boundary(self):
        native = NATIVE.replace(":args (u32)", ":args (u32 u32)")
        self.trait.write_text(TRAIT.replace(NATIVE, native))
        self.policy.write_text("(behavior once :requires counter :input x (math.step x x))")
        self.source.write_text("(vm demo :implements counter :preload once)")
        required = self.machine().limits
        self.assertEqual(required[":stack-cells"], 2)
        for key, requirement in required.items():
            for delta in (-1, 0, 1):
                limits = {k: v + 1 for k, v in required.items()}
                limits[key] = requirement + delta
                options = " ".join(f"{k} {v}" for k, v in limits.items())
                self.source.write_text(
                    f"(vm demo :implements counter :preload once {options})")
                with self.subTest(key=key, delta=delta):
                    if delta == -1:
                        with self.assertRaisesRegex(
                                ValueError, f"{key} does not fit preload requirement {requirement}"):
                            self.machine()
                    else:
                        self.machine()

    def test_reserved_generated_symbols_rejected_by_vm_generation(self):
        for symbol in ("bvm_machine_demo", "bvm_init_machine_demo"):
            self.trait.write_text(TRAIT.replace("machine_step", symbol))
            with self.subTest(symbol=symbol):
                with self.assertRaisesRegex(ValueError, "generated machine prefix"):
                    build_vm(self.source, self.root / "out", trait_path=self.trait,
                             behavior_source=self.policy, declarations="api.h")

    def test_superseded_vm_option_and_inline_body_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            main([str(self.policy), "--emit", "package", "--vm", str(self.source),
                  "--out-dir", str(self.root / "out")])
        self.assertEqual(error.exception.code, 2)
        self.source.write_text("(vm demo :implements counter (body (x) x))")
        with self.assertRaisesRegex(ValueError, "inherits"):
            self.machine()
        self.assertFalse((self.root / "out").exists())

    def test_portability_fixture_rejects_only_data_capacity(self):
        fixture = Path("tests/fixtures/vm_generated")
        trait = fixture / "trait.lizp"
        small = read_machine(fixture / "machine.lizp", trait_path=trait)
        large = read_machine(fixture / "empty.lizp", trait_path=trait)
        compiled, _ = compile_trait_behavior(
            fixture / "replacement.lizp", read_trait(trait), behavior_name="larger")
        report = compiled.report
        required = {
            ":stack-cells": report.stack_cells, ":data-cells": report.data_cells,
            ":binding-slots": report.binding_slots,
            ":scratch-bytes": report.verifier_scratch_bytes,
            ":package-bytes": report.package_bytes, ":fuel": report.entries[0].fuel,
        }
        self.assertEqual(report.persistent_cells, 9)
        self.assertEqual(report.private_cells, 1)
        self.assertEqual({key for key in LIMITS if required[key] > small.limits[key]},
                         {":data-cells"})
        self.assertTrue(all(required[key] <= large.limits[key] for key in LIMITS))

    def test_legacy_text_lowering_remains_lazy_and_filename_ordered(self):
        from frontends.lizp.lower import lower_sources
        from frontends.lizp.resolve import FixtureExports

        for first, diagnostic in (("(", "reader: unclosed list"),
                                  ("unexpected", "expected \\(behavior name")):
            for sources in ({"z.lizp": ")", "a.lizp": first},
                            {"a.lizp": first, "z.lizp": ")"}):
                with self.subTest(sources=sources):
                    with self.assertRaisesRegex(Diagnostic, f"a.lizp:1:1: {diagnostic}"):
                        lower_sources(sources, fixtures=FixtureExports(), interfaces=())


def read_machine_text_limit(key):
    return {":stack-cells": 4, ":data-cells": 8, ":binding-slots": 1,
            ":scratch-bytes": 512, ":package-bytes": 512, ":fuel": 64}[key]
