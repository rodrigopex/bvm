import json
from pathlib import Path
import re
import tempfile
import unittest

from frontends.lizp.trait_build import build_trait, compile_trait_behavior, read_trait
from frontends.lizp.vm_build import build_vm


TRAIT = "(vm-trait counter :id 9100 :input u32 :result u32 %s)"


class StandardLibraryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.trait = self.root / "trait.lizp"
        self.source = self.root / "policy.lizp"
        self.trait.write_text(TRAIT % ":libraries (std)")

    def source_body(self, body, prelude="(import std)"):
        self.source.write_text(
            f"{prelude}\n(behavior step :requires counter :input n {body})")

    def compile(self, body, prelude="(import std)"):
        self.source_body(body, prelude)
        return compile_trait_behavior(self.source, read_trait(self.trait))[0]

    def test_std_opt_in_and_scope(self):
        self.assertEqual(self.compile("(+ 1 2)", "").report.binding_slots, 0)
        with self.assertRaisesRegex(ValueError, r"requires \(import std\)"):
            self.compile("(+ n 1)", "")
        self.assertEqual(self.compile("(+ n 1)", "(import std as s)").report.binding_slots, 1)
        with self.assertRaisesRegex(ValueError, "unknown.*std.add"):
            self.compile("(std.add n 1)")
        self.trait.write_text(TRAIT % "")
        with self.assertRaisesRegex(ValueError, "unknown fixture namespace: std"):
            build_trait(self.source, self.root / "out", trait_path=self.trait)
        self.assertFalse((self.root / "out").exists())

    def test_catalog_collisions_and_legacy_opt_out(self):
        custom = ("(defnative %s :id %s :args (u32 u32) :returns u32 "
                  ":c-function user_add :effects inline-safe :binding frame)")
        for option, diagnostic in (
            (":libraries std", "requires a list"),
            (":libraries (std std)", "duplicate library"),
            (":libraries (zephyr)", "must occur together"),
            (":libraries (unknown)", "unknown or duplicate library"),
            (":libraries (std) " + custom % ("app.add", "#x53544411"), "ID or name conflicts"),
            (":libraries (std) " + custom % ("lizp.scalar.u32.add", "17"), "ID or name conflicts"),
            (":libraries (std) " + custom % ("std.add", "17"), "library namespace conflicts"),
        ):
            with self.subTest(option=option), self.assertRaisesRegex(ValueError, diagnostic):
                self.trait.write_text(TRAIT % option)
                read_trait(self.trait)
        self.trait.write_text(TRAIT % (custom % ("lizp.scalar.u32.add", "17")))
        self.assertEqual(self.compile("(+ n 1)", "").report.binding_slots, 1)
        self.trait.write_text(TRAIT % (custom % ("std.add", "17")))
        self.assertEqual(self.compile("(std.add n 1)").report.binding_slots, 1)

    def test_preload_standalone_parity(self):
        self.source_body("(+ n 1)")
        machine = self.root / "machine.lizp"
        machine.write_text("(vm demo :implements counter :preload step)")
        package = self.root / "package"
        generated = self.root / "generated"
        build_trait(self.source, package, trait_path=self.trait)
        build_vm(machine, generated, trait_path=self.trait, behavior_source=self.source,
                 declarations="bvm.h")
        text = (generated / "bvm_machine_demo.c").read_text()
        embedded = re.search(r"demo_package\[\] = \{([^}]+)\}", text).group(1)
        self.assertEqual(bytes(int(byte, 16) for byte in embedded.split(",")),
                         (package / "package.bvmp").read_bytes())
        report = json.loads((generated / "vm_resources.json").read_text())
        self.assertEqual(report["native_count"], 20)
        self.assertEqual(report["preload_requirements"][":binding-slots"], 1)
        self.assertIn('#include "bvm_std.h"', text)
