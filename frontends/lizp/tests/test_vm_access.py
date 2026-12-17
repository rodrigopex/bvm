import contextlib
import io
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from frontends.lizp.cli import main
from frontends.lizp.vm_build import build_access, build_vm, machine_symbol, read_machine
from frontends.lizp.tests.test_trait_build import TRAIT
from frontends.lizp.tests.test_vm_build import BOUNDS


class VMAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sources = []
        for name in ("demo", "demo_config", "demo_init"):
            source = self.root / f"{name}.lizp"
            source.write_text(f"(vm {name} :implements counter {BOUNDS})")
            self.sources.append(source)

    def test_discovery_does_not_lower_or_read_traits_and_is_deterministic(self):
        with patch("frontends.lizp.vm_build.read_machine", side_effect=AssertionError):
            self.assertEqual(main([
                str(self.sources[0]), "--emit", "vm-access", "--out-dir", str(self.root / "a"),
                "--vm-source", str(self.sources[1]), "--vm-source", str(self.sources[2])]), 0)
            build_access(reversed(self.sources), self.root / "b")
        header = (self.root / "a/lz_vms.h").read_bytes()
        self.assertEqual(header, (self.root / "b/lz_vms.h").read_bytes())
        moved = self.root / "moved.lizp"
        moved.write_text(self.sources[0].read_text())
        build_access([moved, *self.sources[1:]], self.root / "c")
        self.assertEqual(header, (self.root / "c/lz_vms.h").read_bytes())

    def test_duplicate_both_locations_before_output(self):
        self.sources[1].write_text("\n  " + self.sources[0].read_text())
        with self.assertRaises(ValueError) as error:
            build_access(self.sources, self.root / "out")
        self.assertIn(f"{self.sources[0]}:1:1", str(error.exception))
        self.assertIn(f"{self.sources[1]}:2:3", str(error.exception))
        self.assertFalse((self.root / "out").exists())

    def test_machine_binding_spans_use_one_immutable_source_read(self):
        source = Path("tests/fixtures/vm_generated/machine.lizp")
        text = source.read_text()
        # A second read would mix syntax/spans with different C binding text,
        # and would also break non-seekable sources such as /dev/stdin.
        with patch("frontends.lizp.vm_build.read_source",
                   side_effect=[text, AssertionError("source read twice")]) as read_source:
            machine = read_machine(source, trait_path=source.parent / "trait.lizp")
        read_source.assert_called_once_with(source)
        self.assertEqual(machine.name, "demo")
        self.assertEqual(machine.trait_name, "counter")

    def test_compile_typed_pointer_and_unknown_name(self):
        build_access(self.sources, self.root)
        cc = shlex.split(os.environ.get("CC", "cc"))
        for name, success in (("demo", True), ("missing", False)):
            source = self.root / "check.c"
            source.write_text('#include "lz_vms.h"\n'
                              'struct bvm_vm *get(void);\n'
                              f'struct bvm_vm *get(void) {{ return LZ_VM_GET({name}); }}\n')
            result = subprocess.run(
                [*cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                 "-I", str(self.root), "-I", str(Path("core").resolve()),
                 "-c", str(source), "-o", str(self.root / "check.o")],
                capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, success, result.stderr)
            if not success:
                self.assertIn("LZ_VM_ACCESS_missing", result.stderr)

    def test_reserved_native_names_and_matching_object_symbols(self):
        trait = self.root / "trait.lizp"
        for symbol in ("lz_vm_object_4_demo", "LZ_VM_GET", "LZ_VM_ACCESS_demo", "bvm_init"):
            trait.write_text(TRAIT.replace("counter_step", symbol))
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                build_vm(self.sources[0], self.root / "out", trait_path=trait,
                         declarations="api.h")
            self.assertFalse((self.root / "out").exists())
        trait.write_text(TRAIT)
        for source in self.sources:
            build_vm(source, self.root / source.stem, trait_path=trait, declarations="api.h")
            generated = (self.root / source.stem /
                         f"bvm_machine_{source.stem}.c").read_text()
            self.assertIn(f"struct bvm_vm {machine_symbol(source.stem)} =", generated)
            self.assertNotIn("bvm_init_machine_", generated)

    def test_cli_rejects_non_access_options_and_legacy_sources(self):
        for args in (["--trait", "missing"], ["--declarations", "api.h"],
                     ["--tier", "builtins"], ["--behavior-source", "missing"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main([str(self.sources[0]), "--emit", "vm-access",
                      "--out-dir", str(self.root / "out"), *args])
        self.sources[0].write_text("(vm demo :interface 1)")
        with self.assertRaisesRegex(ValueError, "trait-backed"):
            build_access(self.sources, self.root / "out")
        self.assertFalse((self.root / "out").exists())

    def test_removed_vm_option_cannot_abbreviate_vm_source(self):
        # With argparse abbreviation enabled this otherwise-valid access build
        # would silently accept the removed machine-bound package option.
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            main([str(self.sources[0]), "--emit", "vm-access", "--vm", str(self.sources[1]),
                  "--out-dir", str(self.root / "out")])
        self.assertEqual(error.exception.code, 2)
        self.assertFalse((self.root / "out").exists())
