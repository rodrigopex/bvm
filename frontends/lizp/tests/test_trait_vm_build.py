import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from frontends.lizp.cli import main
from frontends.lizp.trait_build import build_trait
from frontends.lizp.vm_build import LIMITS, build_vm, read_machine
from frontends.lizp.tests.test_trait_build import NATIVE, SOURCE, TRAIT
from frontends.lizp.tests.test_vm_build import BOUNDS


class TraitMachineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.vm = self.root / "vm.lizp"
        self.trait = self.root / "trait.lizp"
        self.source = self.root / "policy.lizp"
        self.trait.write_text(TRAIT)
        self.source.write_text(SOURCE)
        self.vm.write_text("(vm demo :implements counter :preload once)")

    def machine(self, **kwargs):
        return read_machine(self.vm, trait_path=self.trait,
                            behavior_source=self.source, **kwargs)

    def build(self, output="out", **kwargs):
        return build_vm(self.vm, self.root / output, trait_path=self.trait,
                        behavior_source=self.source, declarations="api.h", **kwargs)

    def test_parity_macro_order_scope_and_locations(self):
        sources = (
            SOURCE,
            "(defmacro act (v) `(counter.step ,v))\n"
            "(behavior once :requires counter :input x (act x))",
            "(behavior once :requires counter :input x"
            " (defun act ((v u32)) :returns u32 (counter.step v)) (act x))\n"
            "(defmacro act (v) `,v)",
            "(behavior once :requires counter :input x (step x))\n(use counter)",
        )
        for text in sources:
            with self.subTest(text=text):
                self.source.write_text(text)
                build_trait(self.source, self.root / "standalone", trait_path=self.trait,
                            behavior_name="once", tier="templates")
                self.assertEqual(self.machine(tier="templates").preload.data,
                                 (self.root / "standalone/package.bvmp").read_bytes())
                self.build(tier="templates")
                generated = (self.root / "out/bvm_machine_demo.c").read_text()
                embedded = re.search(r"demo_package\[\] = \{([^}]+)\}", generated).group(1)
                self.assertEqual(bytes(int(byte, 16) for byte in embedded.split(",")),
                                 (self.root / "standalone/package.bvmp").read_bytes())
        self.source.write_text("(behavior once :requires counter :input x\n  missing)")
        with self.assertRaisesRegex(ValueError, r"policy.lizp:2:3: unknown"):
            self.machine()
        self.source.write_text("(behavior once :requires counter :input x\n  (u32 -1))")
        self.assertEqual(self.machine().warnings[0].span.line, 2)

    def test_empty_explicit_and_partial_preload_inference(self):
        self.vm.write_text(f"(vm demo :implements counter {BOUNDS})")
        self.assertIsNone(read_machine(self.vm, trait_path=self.trait).preload)
        for key in LIMITS:
            text = " ".join(f"{k} {v}" for k, v in {
                ":stack-cells": 4, ":data-cells": 8, ":binding-slots": 1,
                ":scratch-bytes": 512, ":package-bytes": 512, ":fuel": 64
            }.items() if k != key)
            self.vm.write_text(f"(vm demo :implements counter {text})")
            with self.assertRaisesRegex(ValueError, f"empty VM requires explicit {key}"):
                read_machine(self.vm, trait_path=self.trait)
        self.vm.write_text("(vm demo :implements counter :preload once :package-bytes 1024)")
        machine = self.machine()
        self.assertEqual(machine.limits[":package-bytes"], 1024)
        self.assertEqual(machine.limits[":data-cells"], machine.preload.report.data_cells)

    def test_reject_before_output(self):
        cases = (
            ("(vm demo :implements wrong :preload once)", "supplied trait"),
            ("(vm demo :implements counter :preload absent)", "unknown behavior"),
            ("(vm demo :implements counter :sealed t)", "requires :preload"),
            ("(vm demo :implements counter :preload once :input u32)", "unknown"),
            ("(vm demo :implements counter :preload once (grant 17))", "inherits"),
            ("(vm demo :implements counter :preload once " + NATIVE + ")", "inherits"),
            ("(vm demo :implements counter :preload once :preload once)", "duplicate"),
            ("(vm demo :implements counter :preload)", "missing value"),
            ("(vm demo :implements counter :preload 3)", "preload name"),
        )
        for text, message in cases:
            self.vm.write_text(text)
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, message):
                self.build()
            self.assertFalse((self.root / "out").exists())
        self.vm.write_text("(vm demo :implements counter :preload once)")
        requirements = self.machine().limits
        for key, value in requirements.items():
            self.vm.write_text(f"(vm demo :implements counter :preload once {key} {value - 1})")
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.build()
            self.assertFalse((self.root / "out").exists())
        self.vm.write_text("(vm demo :implements counter :preload once)")
        self.source.write_text(SOURCE.replace(":requires counter", ":requires wrong"))
        with self.assertRaisesRegex(ValueError, "supplied trait"):
            self.build()
        self.assertFalse((self.root / "out").exists())

    def test_sealed_empty_and_valid_range_short_stack(self):
        self.vm.write_text(f"(vm demo :implements counter {BOUNDS} :sealed t)")
        with self.assertRaisesRegex(ValueError, "sealed VM requires a preload"):
            build_vm(self.vm, self.root / "out", trait_path=self.trait,
                     declarations="api.h")
        self.assertFalse((self.root / "out").exists())
        self.trait.write_text(TRAIT.replace(":args (u32)", ":args (u32 u32)"))
        self.source.write_text(
            "(behavior once :requires counter :input x (counter.step x x))")
        self.vm.write_text("(vm demo :implements counter :preload once :stack-cells 1)")
        with self.assertRaisesRegex(
                ValueError, ":stack-cells does not fit preload requirement 2"):
            self.build()
        self.assertFalse((self.root / "out").exists())

    def test_missing_inputs_and_cli_options(self):
        for kwargs in ({}, {"trait_path": self.trait},
                       {"trait_path": self.root / "absent", "behavior_source": self.source},
                       {"trait_path": self.trait, "behavior_source": self.root / "absent"}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, OSError)):
                build_vm(self.vm, self.root / "out", declarations="api.h", **kwargs)
        base = [str(self.vm), "--out-dir", str(self.root / "out")]
        for options in (
            ["--behavior-source", str(self.source)],
            ["--emit", "package", "--trait", str(self.trait),
             "--behavior-source", str(self.source)],
            ["--emit", "vm", "--trait", str(self.trait), "--behavior", "once"],
            ["--emit", "vm", "--trait", str(self.trait)],
            ["--emit", "vm", "--trait", str(self.trait), "--declarations", "api.h",
             "--grant", "17"],
            ["--emit", "vm", "--trait", str(self.trait), "--declarations", "api.h",
             "--behavior-source", str(self.source), "--embedded-instance="],
        ):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([*base, *options])
                self.assertEqual(error.exception.code, 2)
        self.assertFalse((self.root / "out").exists())

    def test_determinism_full_native_contract_and_sealing(self):
        extra = NATIVE.replace("counter.step", "extra.unused").replace(":id 17", ":id 4")
        self.trait.write_text(TRAIT.replace(NATIVE, NATIVE + extra))
        for output in ("a", "b"):
            self.assertEqual(main([
                str(self.vm), "--emit", "vm", "--trait", str(self.trait),
                "--behavior-source", str(self.source), "--declarations", "api.h",
                "--out-dir", str(self.root / output)]), 0)
        files = lambda output: {p.name: p.read_bytes() for p in (self.root / output).iterdir()}
        self.assertEqual(files("a"), files("b"))
        report = json.loads(files("a")["vm_resources.json"])
        self.assertEqual(report["interface_id"], 9100)
        self.assertEqual(report["native_count"], 2)
        self.assertEqual([row["id"] for row in report["natives"]], [4, 17])
        self.assertEqual(report["natives"][1],
                         {"id": 17, "args": ["type.u32"], "result": "type.u32",
                          "effects": "nonblocking"})
        self.assertEqual(report["preload_requirements"][":binding-slots"], 1)
        self.trait.write_text(TRAIT.replace(NATIVE, extra + NATIVE))
        self.build("c")
        self.assertEqual(files("a"), files("c"))
        # Input location must not leak into generated C, resources, or package.
        moved_trait = self.root / "moved-trait.lizp"
        moved_trait.write_text(self.trait.read_text())
        moved_policy = self.root / "moved-policy.lizp"
        moved_policy.write_text(self.source.read_text())
        moved_vm = self.root / "moved-vm.lizp"
        moved_vm.write_text(self.vm.read_text())
        build_vm(moved_vm, self.root / "moved", trait_path=moved_trait,
                 behavior_source=moved_policy, declarations="api.h")
        self.assertEqual(files("a"), files("moved"))
        self.vm.write_text("(vm demo :implements counter :preload once :sealed t)")
        self.assertTrue(self.machine().sealed)
        self.build()
        generated = (self.root / "out/bvm_machine_demo.c").read_text()
        self.assertIn(".sealed = true", generated)
        self.assertIn("struct bvm_vm_provision", generated)
        self.assertNotIn("bvm_init_machine_", generated)
        self.assertIn("exact adapter prototype", generated)
