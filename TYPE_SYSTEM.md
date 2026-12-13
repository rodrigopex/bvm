# Lizp Type System and Numeric Semantics

This is the authoritative Lizp type-system specification. For how the type system fits into the compiler, runtime, and native integrations, see [Type System Integration](PROJECT.md#13-type-system-integration).

**Status:** Language design, not implemented. Enums, user-defined aliases, shifts, and remainder retain the proposal status noted below. This specification does not extend the frozen [ISA v0](spec/isa-v0.md) or change the [current implementation phase](PLAN.md#current-phase). Zephyr remains the sole firmware target.

## 1. Static types and the built-in namespace

The host compiler resolves all types and infers them when unambiguous. Types have predictable representations and storage requirements for interoperability with C interfaces and structured messages. Runtime values need no type tags, boxing, garbage collection, or dynamic type inference. Numeric behavior must not depend on native C overflow, promotion, or conversion quirks.

The reserved `type` namespace contains built-in types, type constructors, conversion operations, and type-associated constants. It is automatically exposed in every file: `type.u32`, `type.array`, `type.ref`, and `type.u32.max` can also be written `u32`, `array`, `ref`, and `u32.max`. No `(import type)` or `(use type)` is required. Both spellings have the same canonical identity. Imported names must not silently replace built-ins; user-defined types belong to their declaring library namespaces.

| Canonical type | Meaning | 32-bit BVM cells |
|---|---|---:|
| `type.bool` | Boolean | 1 |
| `type.i8`, `type.u8` | Signed and unsigned 8-bit integers | 1 |
| `type.i16`, `type.u16` | Signed and unsigned 16-bit integers | 1 |
| `type.i32`, `type.u32` | Signed and unsigned 32-bit integers | 1 |
| `type.i64`, `type.u64` | Signed and unsigned 64-bit integers | 2 |
| `type.f32` | 32-bit floating point | 1 |
| `type.f64` | 64-bit floating point | 2 |
| `type.void` | No returned value | 0 |

These are the designed stack widths, not a list of types supported by the current VM. A sub-cell value's declared type still determines its numeric range. Persistent state and native data may use their natural storage widths rather than the operand-stack representation. Integer limits such as `type.u8.max` (`u8.max`, 255) and `type.i32.min` (`i32.min`, −2147483648) have their associated type and require no dedicated runtime storage.

## 2. Inference, literals, and annotations

The compiler infers types from literals, variable initializers, function arguments and results, native signatures, schema properties, structured message descriptors, symbolic references, and expression operands. An inferred or declared variable type is fixed; reassignment cannot change it. Functions can omit annotations only when their types can be inferred unambiguously.

```lisp
(defvar count 0)                 ;; i32 by default
(defvar count-u 0 :type u32)
(defvar enabled t)               ;; bool
(defvar voltage 3.3)             ;; f32 by default
(defvar precise 3.3 :type f64)

(defun increment ((value u32))
  :returns u32
  (+ value 1))                   ;; 1 is u32 here
```

An integer literal starts as a compile-time integer. It takes the expected type when its value fits, including in native arguments, initializers, properties, and arithmetic. For example, `1000` in `(kernel.sleep 1000)` takes `u32` if the exported signature expects `u32`. Without context it defaults to `i32`; an out-of-range literal is an error, not a request for automatic widening. A floating-point literal takes an expected floating-point type or defaults to `f32`. Convert directly from the literal to the expected precision, including in an explicit form such as `(f64 3.14)`, without first rounding to `f32`.

`defvar` uses `:type`, function signatures can annotate parameters as `(name type)` and results with `:returns`, `let` can infer from each initializer, and `defcomponent` declares property types explicitly. A typed event field such as `ev.temperature` can supply an inferred local or parameter type.

## 3. Conversions and mixed-type expressions

An implicit conversion is allowed in initialization, assignment, function arguments, and return values only if **every** source value can be represented exactly in the destination. For example, `u16` → `i32` is allowed; `u32` → `u16`, `i32` ↔ `u32`, and `u32` → `f32` are not. Contextual typing of a literal is not a conversion from an already-typed value.

Explicit conversion uses `(type.u8 value)` or `(u8 value)`. Integer conversions preserve the low-order bits and use two's-complement interpretation for signed destinations: `(u8 1000)` is `232`, `(u8 -1)` is `255`, and `(i8 255)` is `-1`. Explicit integer narrowing does not cause an arithmetic overflow fault. The compiler warns about potentially lossy explicit conversions and may omit the warning when it proves the value is representable. Warnings do not add target logging.

Arithmetic and numeric comparisons require operands of the same concrete numeric type, even when one could otherwise widen losslessly. Lizp does not use C promotions. For `a : u16` and `b : u32`, `(+ a b)` is an error and `(+ (u32 a) b)` is valid. A literal in `(+ a 1)` can take the type of `a`; the result is `u16`, not `i32`.

## 4. Integer arithmetic and bitwise operations

Ordinary integer `+`, `-`, `*`, and `/` are **checked**. The result must fit the operand type. Reject statically known overflow or division by zero; otherwise report a controlled execution fault through the BVM execution interface. For example, `(+ (u8 255) 1)`, `(/ i32.min -1)`, and `(/ 100 0)` are compile-time errors. Incrementing a runtime `u8` value of 255 faults instead of wrapping. Integer division truncates toward zero (`(/ -7 3)` is `-2`). A proposed remainder operation, `rem`, follows that quotient rule: for a representable quotient `q`, `a = q * b + remainder`, so `(rem -7 3)` is `-1`. A separate mathematical modulo operation is not decided.

The `math.wrap` and `math.sat` subnamespaces provide explicit `add`, `sub`, and `mul` policies. Wrap reduces modulo $2^w$ for operand width $w$ and interprets signed results as two's-complement bit patterns. Saturation clamps to the type's minimum or maximum. Both follow `import`, `as`, and `use`; policy selection happens at compile time. Typed native functions can implement the operations without new BVM instructions.

| Operation on `u8` values 250 and 10 | Result |
|---|---|
| `(+ a b)` | Overflow |
| `(math.wrap.add a b)` | 4 |
| `(math.sat.add a b)` | 255 |

Integer bitwise operations use `bitwise` rather than Boolean names. The initial proposed set is `bitwise.and`, `bitwise.or`, `bitwise.xor`, `bitwise.not`, `bitwise.shl`, `bitwise.shr`, and `bitwise.sar`. Non-shift binary operations require equal concrete integer types after contextual literal typing and preserve width and signedness: `(bitwise.xor (u8 10) 30)` is `u8` 20, and `(bitwise.not (u8 0))` is `u8` 255. Exposing `bitwise` cannot silently override `and`, `or`, or `not`.

Proposed shifts act on fixed-width bit patterns: left shift discards bits beyond the width, logical right shift fills with zeros, and arithmetic right shift preserves the sign bit. A count must be non-negative and less than the operand width. Invalid counts are compile-time errors when known and controlled faults otherwise. Shifts are not checked multiplication or division. Final names, count types, and signedness combinations remain open; rotations and other specialized operations are later extensions.

## 5. Floating point and Booleans

Runtime floating point is optional. A Zephyr firmware build can export `f32` operations, `f64` operations, both, or neither. The compiler and independent verifier must check the firmware manifest; host support does not imply runtime support. Host evaluation and the deferred static backend may support floating-point computation independently.

| Explicit float-to-integer input | Result |
|---|---|
| In-range finite value | Truncate toward zero; preserve integral values |
| Finite value above or below the destination range | Clamp to the corresponding limit |
| Positive or negative infinity | Destination maximum or minimum, respectively |
| NaN | Zero |

Thus `(i32 -42.9)` is `-42`, `(u8 1000.5)` is `u8.max`, and `(u32 -100.5)` is `u32.min`. Potential information loss is a compile-time warning, including when the exact input is known only at runtime. Implement this deterministically without out-of-range native C casts. Other integer/float conversions follow the lossless implicit rule; exact rounding for integer-to-float and float-to-float, and special-value behavior for floating-point arithmetic, remain open.

`t` and `nil` are `bool` values. Conditions require `bool`, not Lisp truthiness or integer coercion: `(when counter ...)` is invalid when `counter` is numeric; `(when (/= counter 0) ...)` is valid. `and` and `or` short-circuit, and `and`, `or`, and `not` take and return Boolean values. Boolean operations are distinct from integer bitwise operations, and Boolean values do not implicitly convert to or from numeric types.

## 6. Compound types, references, and native channels

Static configuration and runtime behaviors share the type system, not necessarily the same storage representation or available operations.

| Capability | Deferred static configuration | Runtime behavior |
|---|---|---|
| Fixed-width integers and Booleans | Supported by design | Supported by design; widths staged |
| Floating point and bitwise operations | Host evaluation | When provided by the target |
| Strings and arrays | Schema-validated values | Bounded storage, when supported |
| Structured data | Typed configuration | Statically allocated or borrowed |
| Component and native references | Symbolic identities | Typed handles or binding IDs, when exported |
| Enums and type aliases | Proposed | Proposed |
| Arbitrary lists and arbitrary-precision integers | Compile-time only | Not supported |

`(type.array u32)` denotes a variable-length static array, and `(type.array u32 4)` fixes the length. Quoted lists remain the literal static-array syntax. Runtime arrays must have statically bounded storage; they do not grow dynamically. Structured fields such as `ev.temperature` have types supplied by native descriptors. Nested values, construction, mutation, and lifetimes need a separate design. Function values, if supported by host macros, are outside the initial runtime design.

`(type.ref network.interface)` (or `(ref network.interface)`) constrains a component reference to a compatible schema. References are opaque and statically typed. `&comp.eth` may have type `(ref network.interface)`, `&comp.cloud` type `(ref mqtt.client)`, `&dt.label.uart0` type `dt.node`, and `&zbus.obs.monitor` type `zbus.observer`. No reference grants raw memory access or pointer arithmetic. A usable static reference does not imply a corresponding runtime export.

`(zbus.channel.declare sensor-data sensor-message)` associates `&zbus.chan.sensor-data` with the declared message type. The compiler validates the association against the target's exported interface. The declaration describes an existing native channel: it does not instantiate, allocate, initialize, or subscribe to it. C owns the actual channel and its storage. The compiler derives the type of `ev` in `(on &zbus.chan.sensor-data (ev) ...)` from the association. It checks field existence and types, numeric operands, native message arguments, and channel/message compatibility. The compiler may use parameterized native reference types internally without requiring developers to spell them out.

## 7. Proposed enumerations and user-defined type aliases

```lisp
(defenum network.connection-state
  :type u8
  (disconnected 0)
  (connecting 1)
  (connected 2)
  (failed 3))

(deftype units.milliseconds u32)
```

- **Enumerations:** `defenum` is a proposed declaration with an explicit integer representation and fixed symbolic members, e.g. `network.connection-state.connected`. Members follow ordinary aliasing and namespace exposure, including `(use net.connection-state)` after `(import network as net)`. Member values can infer the enum type. Different enums are incompatible even if storage is identical; ordinary integers and arithmetic do not implicitly operate on enum values. Explicit enum-to-integer conversion may be supported, while integer-to-enum conversion must validate membership and remains open. The compiler and verifier would track enum identity without runtime tags, symbolic lookup, or allocation.
- **Native C enums:** the manifest should describe identity, named numeric members, actual storage width and signedness, and associated native signatures and fields. Validate the C representation or use an explicit conversion boundary. Do not assume all C enums have the same layout or allow duplicate definitions to disagree. Manifest generation and ABI validation for enums remain open.
- **Type aliases:** `deftype` is proposed to start with transparent aliases: `units.milliseconds` is another spelling of `u32`. The declaring library owns the name; a dedicated namespace such as `units.type` is optional. Distinct semantic types sharing a representation, e.g. milliseconds versus millivolts, are deferred. Neither design requires per-value type metadata.

## 8. Combined example

The firmware in this example exports the channels, message descriptors (`ev.temperature` is `i16`), execution context, and native operations used below. The example is illustrative, not a shipped interface or complete error-handling policy.

```lisp
(import kernel as k)
(import zbus as zb)
(import math as m)
(import bitwise as bw)
(use zb.chan)

(zb.channel.declare sensor-data sensor-message)
(zb.channel.declare alarm alarm-message)

(defconst temperature-limit (i16 50))
(defconst alarm-mask (u32 1))

(behavior monitoring
  (defvar samples 0 :type u32)
  (defvar alarms 0 :type u16)
  (defvar flags 0 :type u32)
  (defvar enabled t)

  (defun critical-temperature-p ((temperature i16))
    :returns bool
    (> temperature temperature-limit))

  (on &sensor-data (ev)
    (setf samples (m.wrap.add samples 1))
    (when (and enabled (critical-temperature-p ev.temperature))
      (setf alarms (m.sat.add alarms 1))
      (setf flags (bw.or flags alarm-mask))
      (zb.pub &alarm
        :active t
        :temperature ev.temperature
        :timestamp (k.uptime))))

  (defentry reset ()
    (setf samples 0)
    (setf alarms 0)
    (setf flags 0))

  (defentry disable ()
    (setf enabled nil)))
```

## 9. Verification and diagnostics

BVM uses untagged 32-bit cells. Compilation and independent verification need operand and stack types, function and native signatures, persistent state types and offsets, structured field descriptors, reference compatibility, stack and memory requirements, and target numeric capabilities. Type information can live in bytecode metadata, manifests, and verifier descriptors; it need not accompany each value. The verifier must independently check types and capacities before execution. The core remains independent of Lizp syntax and library namespaces.

| Outcome | Examples |
|---|---|
| Compilation error | Implicit narrowing, mixed-type arithmetic, non-Boolean conditions, known overflow or zero divisor, incompatible references, nonexistent fields, unsupported target operations |
| Compilation warning | Potentially lossy explicit integer narrowing or float conversion |
| Controlled execution fault | Runtime checked overflow, integer division by zero, invalid shift counts if shifts are supported |

## 10. Remaining design questions

| Area | Still to specify |
|---|---|
| Floating point | Rounding for integer-to-float and float-to-float; arithmetic semantics for NaN, infinity, overflow, and division by zero |
| Remainder and shifts | Final names and modulo distinction; shift-count types and signedness combinations |
| Enums and aliases | Final declaration and member syntax; integer-to-enum validation; native enum manifest generation and ABI validation; type ownership; distinct semantic types |
| Strings, arrays, and structured values | String names, capacities, encoding, and lifetime; runtime array storage, indexing, bounds checks, and mutation; structured declarations, construction, ownership, and field access |
| Compiler types | Function inference and specialization boundaries; parameterized native type representation and syntax; additional constants such as `u32.bits` and `u32.size` |
| BVM representation and faults | Cell ordering, alignment, sign extension, and native ABI beyond v0; fault reporting, recovery, and side effects |

**Infer when possible. Require explicit intent when necessary. Never silently lose information.**

**Static types. Predictable resources. Dynamic behavior.**
