"""Proposed fixed u32 machine surface; package v1 and legacy builds are unchanged."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
from tools.bvm_package import SleepContract

from .macros import head
from .native_build import (
    Manifest, ManifestError, _declaration_include, _symbol,
    _uint, generate_c, read_source,
)
from .reader import Diagnostic, ListNode, Literal, Symbol, read


# Units match bvm_vm_config, including scratch bytes and per-bank binding slots.
# A minimal u32 echo package is a 50-byte header, 15-byte entry and HALT;
# its scratch quota is 2*1 + 1*(4+1) + 1 = 8 bytes (package-v1 formula).
LIMITS = {
    ":stack-cells": (65534, 1), ":data-cells": (65535, 0),
    ":binding-slots": (65535, 0), ":scratch-bytes": (0xFFFFFFFF, 8),
    ":package-bytes": (0xFFFFFFFF, 66), ":fuel": (65535, 1),
}


def machine_declaration(path, *, text=None):
    """Read identity only: no trait/preload loading or behavior lowering."""
    forms = read(read_source(path) if text is None else text, str(path))
    if len(forms) != 1 or head(forms[0]) != "vm" or len(forms[0].items) < 2:
        raise Diagnostic("expected exactly one (vm NAME ...) declaration")
    vm = forms[0]
    name = _symbol(vm.items[1], "a machine name")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name, re.ASCII):
        raise Diagnostic("machine name must be a lowercase C identifier", vm.span)
    return vm, name


def machine_symbol(name):
    # Length-delimited public identity keeps object/helper namespaces disjoint.
    return f"lz_vm_object_{len(name)}_{name}"


def build_access(sources, output_dir):
    declarations = {}
    for source in sources:
        vm, name = machine_declaration(source)
        if name in declarations:
            first = declarations[name]
            raise Diagnostic(f"duplicate public VM name {name}; first declaration at "
                             f"{first.source}:{first.line}:{first.column}", vm.span)
        if not any(isinstance(item, Symbol) and item.name == ":implements"
                   for item in vm.items[2:]):
            raise Diagnostic("VM access requires a trait-backed :implements declaration", vm.span)
        declarations[name] = vm.span
    lines = ['#ifndef LZ_VMS_H', '#define LZ_VMS_H', '#include "bvm_vm.h"',
             '#define LZ_VM_GET(name) LZ_VM_ACCESS_##name']
    for name in sorted(declarations):
        symbol = machine_symbol(name)
        lines.extend((f"extern struct bvm_vm {symbol};",
                      f"#define LZ_VM_ACCESS_{name} (&{symbol})"))
    lines.append("#endif")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "lz_vms.h").write_text("\n".join(lines) + "\n", encoding="ascii")


def _requirements(compiled):
    report = compiled.report
    return {
        ":stack-cells": report.stack_cells,
        ":data-cells": report.data_cells,
        ":binding-slots": report.binding_slots,
        ":scratch-bytes": report.verifier_scratch_bytes,
        ":package-bytes": report.package_bytes,
        ":fuel": report.entries[0].fuel,
    }


@dataclass(frozen=True)
class Machine:
    name: str
    manifest: Manifest
    limits: dict[str, int]
    sealed: bool
    preload: object
    warnings: tuple
    trait_name: str | None = None
    sleep: SleepContract | None = None


def _form(span, name, *items):
    return ListNode((Symbol(name, span), *items), span)


def read_machine(path, tier="builtins", *, trait_path=None, behavior_source=None):
    text = read_source(path)
    vm, name = machine_declaration(path, text=text)
    fields, children = {}, []
    items = vm.items[2:]
    index = 0
    while index < len(items):
        item = items[index]
        if isinstance(item, ListNode):
            children.append(item)
            index += 1
            continue
        key = _symbol(item, "a VM option")
        if key not in {*LIMITS, ":sealed",
                       ":implements", ":preload", ":allow-msleep"} or key in fields:
            raise Diagnostic(f"unknown or duplicate VM option: {key}", item.span)
        if index + 1 == len(items):
            raise Diagnostic(f"missing value for {key}", item.span)
        fields[key] = items[index + 1]
        index += 2
    from .trait_build import read_trait
    if ":implements" not in fields:
        raise Diagnostic("VM requires :implements TRAIT", vm.span)
    if trait_path is None:
        raise Diagnostic(":implements requires explicit --trait", fields[":implements"].span)
    trait = read_trait(trait_path)
    if _symbol(fields[":implements"], "trait name") != trait.name:
        raise Diagnostic(f"VM implements {fields[':implements'].name}, supplied trait is "
                         f"{trait.name}", fields[":implements"].span)
    if children:
        raise Diagnostic("trait-backed VM inherits its contract and natives; "
                         "use :preload instead of inline declarations", vm.span)
    allow_msleep = False
    if ":allow-msleep" in fields:
        value = fields[":allow-msleep"]
        if not isinstance(value, Literal) or type(value.value) is not bool:
            raise Diagnostic(":allow-msleep requires t or nil", value.span)
        allow_msleep = value.value
    if allow_msleep != (trait.sleep is not None):
        raise Diagnostic("msleep-enabled trait requires :allow-msleep t; "
                         "opt-in without that trait is forbidden", vm.span)
    sealed = False
    if ":sealed" in fields:
        value = fields[":sealed"]
        if not isinstance(value, Literal) or type(value.value) is not bool:
            raise Diagnostic(":sealed requires t or nil", fields[":sealed"].span)
        sealed = value.value
    manifest = trait.manifest
    if any(row.symbol == "bvm_init" or
           row.symbol.startswith(("bvm_machine_", "bvm_init_machine_", "lz_vm_", "LZ_VM_"))
           for row in manifest.natives):
        raise ManifestError("native symbol conflicts with generated machine prefix")
    preload, warnings = None, ()
    if ":preload" in fields:
        from .trait_build import compile_trait_behavior, _name
        selected = _name(fields[":preload"], "preload name")
        if behavior_source is None:
            raise Diagnostic(":preload requires explicit --behavior-source", fields[":preload"].span)
        preload, warnings = compile_trait_behavior(
            behavior_source, trait, behavior_name=selected, tier=tier)
    elif behavior_source is not None:
        raise Diagnostic("--behavior-source requires :preload NAME", vm.span)
    if sealed and preload is None:
        raise Diagnostic("sealed VM requires a preload", vm.span)
    inferred = _requirements(preload) if preload is not None else {}
    limits = {}
    for key, (maximum, minimum) in LIMITS.items():
        if key in fields:
            limits[key] = _uint(fields[key], maximum, key, minimum)
        elif key in inferred:
            limits[key] = inferred[key]
        else:
            raise Diagnostic(f"empty VM requires explicit {key}", vm.span)
        if limits[key] < inferred.get(key, 0):
            raise Diagnostic(f"{key} does not fit preload requirement {inferred[key]}", vm.span)
    return Machine(name, manifest, limits, sealed, preload, warnings,
                   trait.name if trait else None, trait.sleep)


def machine_resources(machine):
    """Report host provisioning independently of deferred target C generation."""
    data = {
        "name": machine.name, "sealed": machine.sealed, "trait": machine.trait_name,
        "interface_id": machine.manifest.interface_id,
        "signature": {"input": ["type.u32"], "result": ["type.u32"]},
        "native_count": len(machine.manifest.natives),
        "natives": [
            {"id": row.native.id,
             "args": [arg.value for arg in row.native.args],
             "result": row.native.result.value if row.native.result else None,
             "effects": row.native.effects.name.lower()}
            for row in sorted(machine.manifest.natives, key=lambda row: row.native.id)],
        "capacities": machine.limits,
        "preload_requirements": _requirements(machine.preload) if machine.preload else None,
    }
    if machine.sleep is not None:
        data["msleep"] = {
            "sleep_native_id": machine.sleep.sleep_native_id,
            "max_call_ms": machine.sleep.max_call_ms,
            "max_invocation_ms": machine.sleep.max_invocation_ms,
        }
        if machine.preload is not None:
            data["msleep"].update(
                sleep_calls=machine.preload.report.sleep_calls,
                reservation_ms=machine.preload.report.sleep_reservation_ms)
    return data


def build_vm(source, output_dir, *, declarations=None, tier="builtins",
             trait_path=None, behavior_source=None):
    machine = read_machine(source, tier, trait_path=trait_path,
                           behavior_source=behavior_source)
    if machine.sleep is not None:
        raise Diagnostic("msleep machine C emission is deferred to checkpoint #4D "
                         "trusted Zephyr provisioning; no output generated")
    declarations = _declaration_include(declarations)
    _, native_source = generate_c(machine.manifest, declarations, machine=True)
    prefix = f"bvm_machine_{machine.name}"
    object_symbol = machine_symbol(machine.name)
    # All helpers/arrays have internal linkage; each machine gets its own TU.
    header = f"""#ifndef {prefix.upper()}_H
#define {prefix.upper()}_H
#include "bvm_vm.h"
extern struct bvm_vm {object_symbol};
/* Call deinit before reinitializing. Backing remains private and fixed. */
#endif
"""
    lines = [f'#include "{prefix}.h"', f'#include "{declarations}"']
    if any(row.library == "std" for row in machine.manifest.natives):
        lines.append('#include "bvm_std.h"')
    lines.append(native_source)
    pointers = {}
    arrays = (("stack", "uint32_t", ":stack-cells"),
              ("data", "uint32_t", ":data-cells"),
              ("bindings0", "const struct bvm_native_authority *", ":binding-slots"),
              ("bindings1", "const struct bvm_native_authority *", ":binding-slots"),
              ("scratch", "uint8_t", ":scratch-bytes"))
    for name, typ, key in arrays:
        size = machine.limits[key]
        pointers[name] = f"{prefix}_{name}" if size else "NULL"
        if size:
            lines.append(f"static {typ} {prefix}_{name}[{size}];")
    lines.append(f"static const uint8_t {prefix}_types[] = {{BVM_LITERAL_U32, BVM_LITERAL_U32}};")
    l = machine.limits
    lines.append(f"""static const struct bvm_vm_config {prefix}_config = {{
    .interface_id = UINT32_C({machine.manifest.interface_id}),
    .signature = {{1, 1, {prefix}_types}},
    .natives = {"bvm_manifest_natives" if machine.manifest.natives else "NULL"},
    .native_count = {len(machine.manifest.natives)},
    .fuel_ceiling = {l[":fuel"]},
    .package_limit = {l[":package-bytes"]},
    .stack = {pointers["stack"]}, .stack_capacity = {l[":stack-cells"]},
    .data = {pointers["data"]}, .data_capacity = {l[":data-cells"]},
    .bindings = {{{pointers["bindings0"]}, {pointers["bindings1"]}}},
    .binding_capacity = {l[":binding-slots"]},
    .scratch = {pointers["scratch"]}, .scratch_size = {l[":scratch-bytes"]},
    .sealed = {"true" if machine.sealed else "false"}
}};""")
    initial = "NULL"
    if machine.preload is not None:
        data = ", ".join(f"0x{byte:02x}" for byte in machine.preload.data)
        lines.extend((f"static const uint8_t {prefix}_package[] = {{{data}}};",
                      f"static const struct bvm_behavior_image {prefix}_image = "
                      f"{{{prefix}_package, sizeof({prefix}_package)}};"))
        initial = f"&{prefix}_image"
    lines.append(f"""static const struct bvm_vm_provision {prefix}_provision = {{
    &{object_symbol}, &{prefix}_config, {initial}
}};
struct bvm_vm {object_symbol} = {{.private_provision = &{prefix}_provision}};
""")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{prefix}.h").write_text(header, encoding="ascii")
    (output / f"{prefix}.c").write_text("\n".join(lines), encoding="ascii")
    (output / "vm_resources.json").write_text(
        json.dumps(machine_resources(machine), indent=2, sort_keys=True) + "\n", encoding="ascii")
    return machine.warnings
