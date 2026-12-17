import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from frontends.lizp.cli import main
from frontends.lizp.trait_build import build_trait, read_trait


NATIVE = """(defnative counter.step :id 17 :args (u32) :returns u32
 :effects nonblocking :c-function counter_step :binding adapter)"""
TRAIT = f"(vm-trait counter :id 9100 :input u32 :result u32\n {NATIVE})"
SOURCE = """(behavior once :requires counter :input value
  (counter.step value))
(behavior twice :requires counter :input value
  (counter.step (counter.step value)))"""


class TraitBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "policy.lizp"
        self.trait = self.root / "counter.lizp"
        self.source.write_text(SOURCE)
        self.trait.write_text(TRAIT)

    def build(self, name=None, *, text=None, tier="builtins", output="out"):
        if text is not None:
            self.source.write_text(text)
        path = self.root / output
        warnings = build_trait(self.source, path, trait_path=self.trait,
                               behavior_name=name, tier=tier)
        return {p.name: p.read_bytes() for p in path.iterdir()}, warnings

    def test_two_selected_behaviors_reproducible_without_vm_or_header(self):
        packages = []
        for name in ("once", "twice"):
            command = [str(self.source), "--emit", "package", "--trait", str(self.trait),
                       "--behavior", name, "--out-dir"]
            for output in ("a", "b"):
                self.assertEqual(main([*command, str(self.root / output)]), 0)
            first = {p.name: p.read_bytes() for p in (self.root / "a").iterdir()}
            second = {p.name: p.read_bytes() for p in (self.root / "b").iterdir()}
            self.assertEqual(first, second)
            self.assertEqual(set(first), {"package.bvmp", "package.inc", "resources.json"})
            report = json.loads(first["resources.json"])
            self.assertEqual(report["binding_slots"], 1)
            packages.append(first["package.bvmp"])
        self.assertNotEqual(*packages)
        # The independent package reader checks the unchanged wire encoding.
        from tools.bvm_package import (
            Effect, EntryContract, NativeContract, Profile, Provisioning, Signature,
            Type, analyze,
        )
        for package in packages:
            signature = Signature((Type.U32,), (Type.U32,))
            provisioning = Provisioning(
                9100, (EntryContract(1, Profile.THREAD, signature, 64),),
                {17: NativeContract(17, Effect.NONBLOCKING, signature)},
                frozenset({17}), 1024, 16, 16, 1, 4096)
            parsed = analyze(package, provisioning)
            self.assertEqual(parsed.interface_id, 9100)
            self.assertEqual(parsed.imports, (17,))

    def test_c_binding_only_changes_and_unused_declaration_order(self):
        first, _ = self.build("once")
        extra = NATIVE.replace("counter.step", "counter.unused").replace(":id 17", ":id 4")
        for native in (NATIVE.replace("counter_step", "other_spelling"),
                       NATIVE.replace(":binding adapter", ":binding frame"),
                       extra + NATIVE, NATIVE + extra):
            self.trait.write_text(TRAIT.replace(NATIVE, native))
            actual, _ = self.build("once")
            self.assertEqual(first, actual)

    def test_selection_and_required_contract_failures_are_located(self):
        cases = (
            (SOURCE, None, "select --behavior"),
            (SOURCE, "absent", "unknown behavior"),
            ("(behavior once :input x x)", None, "requires :requires"),
            ("(behavior once :requires other :input x x)", None, "supplied trait is counter"),
            ("(behavior once :requires counter x)", None, "requires :input"),
            (SOURCE + "\n(behavior once :requires counter :input x x)", "once",
             "duplicate behavior name"),
            ("(behavior once :requires counter :input x :input y x)", None,
             "duplicate declaration option"),
            ("(behavior once :requires counter :input 3 3)", None, "input binding"),
        )
        for text, name, expected in cases:
            with self.subTest(text=text, name=name):
                with self.assertRaisesRegex(ValueError, expected) as error:
                    self.build(name, text=text)
                self.assertIn(f"{self.source}:", str(error.exception))
        self.build(text="(behavior once :requires counter :input x x)")

    def test_native_policy_and_invalid_trait_declarations(self):
        cases = (
            (TRAIT.replace(":id 9100", ":id 0"), "interface ID"),
            (TRAIT.replace(":input u32", ":input i32"), "only u32"),
            (TRAIT.replace(":result u32", ":result void"), "only u32"),
            (TRAIT.replace(":id 17", ""), "requires :id"),
            (TRAIT.replace(":effects nonblocking", ":effects unknown"), "native effects"),
            (TRAIT.replace(":args (u32)", ":args (u64)"), "native type"),
            (TRAIT.replace(":returns u32", ":returns f32"), "native type"),
            (TRAIT.replace(":binding adapter", ":binding bad"), "binding kind"),
            (TRAIT.replace("counter_step", "for"), "C identifier"),
            (TRAIT.replace(NATIVE, NATIVE + NATIVE), "duplicate native ID"),
            (TRAIT.replace(NATIVE, NATIVE + NATIVE.replace(":id 17", ":id 18")),
             "duplicate native name"),
            (TRAIT.replace(":id 9100", ":id 9100 :id 2"), "duplicate declaration option"),
            (TRAIT.replace(NATIVE, "(grant 17)"), "only keyword defnative"),
            (TRAIT.replace(":result u32", ":result u32 :sealed t"), "declaration option"),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.trait.write_text(text)
                with self.assertRaisesRegex(ValueError, expected) as error:
                    read_trait(self.trait)
                self.assertIn(f"{self.trait}:", str(error.exception))

    def test_different_requirements_and_no_native_or_state_leakage(self):
        source = """(behavior first :requires counter :input x
  (defvar private 2 :type u32)
  (counter.step x))
(behavior second :requires other :input x
  (other.step x))"""
        self.build("first", text=source)
        with self.assertRaisesRegex(ValueError, "supplied trait"):
            self.build("second")
        self.trait.write_text(TRAIT.replace("counter", "other"))
        self.build("second")
        for expr in ("(counter.step x)", "private", "(step x)"):
            text = source.replace("(other.step x)", expr)
            with self.subTest(expr=expr):
                with self.assertRaisesRegex(ValueError, "unknown"):
                    self.build("second", text=text)
        self.trait.write_text(TRAIT)
        with self.assertRaisesRegex(ValueError, "unexposed"):
            self.build(text="(behavior a :requires counter :input x (step x))")

    def test_behavior_cannot_add_permissions_or_contract(self):
        for declaration in ("(defnative other.step :id 3)", "(grant 17)",
                            "(interface 8)", "(entry-abi x 2 () u32 thread)",
                            "(vm v)", "(vm-trait extra)", "(body (x) x)"):
            with self.subTest(declaration=declaration):
                with self.assertRaises(ValueError):
                    self.build(text=f"(behavior a :requires counter :input x {declaration} x)")
                with self.assertRaises(ValueError):
                    self.build(text=declaration + "(behavior a :requires counter :input x x)")
        with self.assertRaisesRegex(ValueError, "declaration option"):
            self.build(text="(behavior a :requires counter :input x :grant 17 x)")

    def test_source_spans_warning_and_macro_provenance(self):
        with self.assertRaisesRegex(ValueError, r"policy.lizp:2:3: unknown"):
            self.build(text="(behavior a :requires counter :input x\n  missing)")
        _, warnings = self.build(text="(behavior a :requires counter :input x\n  (u32 -1))")
        self.assertEqual((warnings[0].span.line, warnings[0].span.column), (2, 3))
        with self.assertRaises(ValueError) as error:
            self.build(text="(defmacro bad () `missing)\n"
                       "(behavior a :requires counter :input x\n  (bad))", tier="templates")
        self.assertIn("policy.lizp:1:19:", str(error.exception))
        self.assertIn("expanded from", str(error.exception))
        self.assertIn("policy.lizp:3:3", str(error.exception))

    def test_macro_visibility_preserves_source_order(self):
        first = """(behavior first :requires counter :input x
  (defun action ((v u32)) :returns u32 (counter.step v))
  (action x))"""
        original, _ = self.build("first", text=first, tier="templates")
        appended = first + """
(defmacro action (v) `,v)
(behavior second :requires counter :input y (action y))"""
        actual, _ = self.build("first", text=appended, tier="templates")
        self.assertEqual(original, actual)
        self.assertEqual(json.loads(actual["resources.json"])["binding_slots"], 1)
        second, _ = self.build("second", tier="templates")
        self.assertEqual(json.loads(second["resources.json"])["binding_slots"], 0)
        # Import/use remain file-wide even when written after the behavior.
        self.build(text="(behavior a :requires counter :input x (step x))\n"
                        "(use counter)")

    def test_missing_and_extra_declarations_have_precise_provenance(self):
        self.trait.write_text("; no declarations\n")
        with self.assertRaisesRegex(ValueError, r"counter.lizp:1:1: expected exactly one"):
            read_trait(self.trait)
        self.trait.write_text(TRAIT + "\n" + TRAIT)
        with self.assertRaisesRegex(ValueError, r"counter.lizp:4:1: expected exactly one"):
            read_trait(self.trait)
        self.trait.write_text(TRAIT)
        for name in (None, "absent"):
            with self.assertRaisesRegex(ValueError, r"policy.lizp:1:1: portable source requires"):
                self.build(name, text="; no behaviors\n")

    def test_later_macros_are_validated_without_becoming_visible_earlier(self):
        behavior = "(behavior first :requires counter :input x x)"
        for prefix, trailing in (
            ("", "(defmacro)"),
            ("", "(defmacro if () `1)"),
            ("(defmacro action (v) `,v)\n", "(defmacro action (v) `,v)"),
        ):
            with self.subTest(trailing=trailing):
                with self.assertRaises(ValueError) as error:
                    self.build("first", text=prefix + behavior + "\n" + trailing,
                               tier="templates")
                self.assertIn(f"{self.source}:", str(error.exception))
        self.assertFalse((self.root / "out").exists())

    def test_mixed_cli_options_fail_before_output(self):
        base = [str(self.source), "--out-dir", str(self.root / "not-created")]
        for options in (
            ["--behavior", "once"], ["--trait", str(self.trait)],
            ["--emit", "raw", "--trait", str(self.trait)],
            *[["--emit", "package", "--trait", str(self.trait), *extra] for extra in (
                ["--vm", "missing"], ["--declarations", "missing.h"],
                ["--embedded-instance", "v"], ["--grant", "17"], ["--trusted-embedded"])],
        ):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([*base, *options])
                self.assertEqual(error.exception.code, 2)
        self.assertFalse((self.root / "not-created").exists())
