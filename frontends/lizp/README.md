# Lizp production scalar frontend

The frontend reads syntax with half-open source spans, expands built-in,
template, or restricted programmable macros, lowers the Phase 3B scalar
subset to typed stack IR, and emits the frozen package-v1 format. It does not
run source or discover firmware exports.

Run from the repository root with
`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest frontends.lizp.tests.test_frontend frontends.lizp.tests.test_lower`
or `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest frontends.lizp.tests.test_package`
or `python3 -B -m frontends.lizp.expand --tier programmable input.lizp`.
Each source is limited to 1,000,000 bytes, 100,000 AST nodes, 128 macro
rewrites, depth 128, evaluator work 10,000, evaluator recursion 64, compile-time
value nodes 10,000, token length 256 characters, and 256-bit integers.
`dotimes` accepts literal bounds 0 through 16. AST nodes cache logical subtree
counts and heights; sharing a node in multiple positions counts once per
position. Rewrites, evaluator work, and value-node budgets are cumulative for
one source. Each CLI invocation creates a fresh reader and expander per input
file. A value budget counts newly constructed logical nodes once per value,
including collection roots and copied/shared child positions. Source syntax and
ordinary evaluator argument/variable references are borrowed and not charged
until copied into a constructed value. Depth is measured in parent-child edges:
the root occupies the current depth and a placed subtree must satisfy
`current_depth + subtree_height - 1 <= 128`. Programmable macros execute only in
the explicit interpreter. Configured reader, expansion, quotation, and evaluator
depths are clamped to 128 to stay below Python's recursion limit. Python
`eval`/`exec`, host imports and plugin loading are absent.

The reader supports ASCII identifiers, decimal and `#x`/`#b`/`#o` integers,
Booleans, proper lists, comments, and quote/quasiquote/unquote/splice. Radix
notations accept a sign after the prefix; they use the same token and integer
limits as decimal. Strings, dotted pairs, other reader dispatch, and nested
active quasiquote are deferred.
`&namespace.identifier` remains a symbolic identifier. `&rest` and `&body` are
parameter markers only and are not references during expansion. Scope-aware
walks preserve declaration and binder slots, initializer expressions before
`:type` metadata, quoted syntax, and executable `on`, entry, function, binding,
and assignment forms. Templates validate parameter references, splice position,
and nested quasiquotation at definition time. Template splicing requires list
syntax; programmable `nil` can represent an empty splice. `when` and literal
`dotimes` are production built-ins. `machine` and `bt` are not production
frontend macros; their application-level expansions remain deferred to roadmap
Phase 8. The programmable subset supports
quote/quasiquote, `if`, parallel `let`, lexically captured and mutually recursive
bounded `labels`, `gensym`, arithmetic/comparison, and syntax-list
`list`/`cons`/`car`/`cdr`/`null`.

Production diagnostics include source coordinates and nested macro call and
definition spans. Each generated identifier occurrence has its own source
span and expansion trace; copies of the same generated identifier share a
binding identity and a wire number. Diagnostics are intentionally not
byte-for-byte compatible with the archived prototype's location-free error
strings. The historical runner is unchanged and remains the compatibility
reference, not an import in production tests.

## Lowering API

Call `lower_sources({filename: text, ...}, fixtures=..., interfaces=..., tier=...)`
from `frontends.lizp.lower`. The result contains `Behavior` IR and source-located
cast warnings. A source error raises `Diagnostic`; invalid host descriptors
raise `ValueError`. For example:

```python
from frontends.lizp.lower import lower_sources
from frontends.lizp.ir import Effects, Scalar
from frontends.lizp.resolve import (
    EntryBinding, FixtureExports, FixtureInterface, intrinsic_binding,
)

result = lower_sources(
    {"counter.lizp": """
        (behavior counter
          (defvar n 0 :type u32)
          (defentry bump ((step type.u32)) :returns u32
            (setf n (+ n step)))
          (defentry-default () n))
    """},
    fixtures=FixtureExports(intrinsics=(
        intrinsic_binding("+", Scalar.U32, 51, Effects.INLINE_SAFE),
    )),
    interfaces=(FixtureInterface("counter", 7, (
        EntryBinding(None, 0), EntryBinding("bump", 20),
    )),),
)
```

## Compile a raw test fixture

`tools/lizpc fixture.lizp --emit raw --out-dir build/fixture` takes one
source file with one behavior and a default entry. Raw mode
supports scalar results but no named entries or data slots. Optional
top-level declarations give C natives a Lizp name and signature:

```lisp
(native calc.add (i32 i32) i32 native_add)
(import calc)
(behavior answer (calc.add 7 3))
```

Arguments are `bool`, `i32` or `u32`; the result can also be `void`.
`native_add` is a C function you supply with the `bvm_native_fn_t` stack-frame
signature; `lizpc` does not discover or generate implementations. The `.bvm`
file holds only instructions, the `.inc` file renders the same bytes for C,
and `_layout.h` declares the required stack capacity and native table. Include
the layout after the C native declarations in the translation unit that runs
the program. Only used natives appear in the table.

This is for trusted test fixtures used with the internal `bvm_exec_raw()`.
For application code, use [instance output](#compile-a-verified-package-or-embedded-instance) and run
the generated behavior with `bvm_exec_inst()`.

## Package emitter

Call `emit_package(behavior)` from `frontends.lizp.package` with one lowered
`ir.Behavior`. It returns an immutable `CompiledPackage`: `.data` is the
deterministic package-v1 byte sequence and `.report` is a frozen standard-library
dataclass resource report. The report gives total package bytes, maximum
per-entry operand stack cells, total data cells, import binding slots, maximum
portable verifier scratch quota, and the persistent/private cell breakdown.
Each entry report includes its stable ID, slice byte length, instruction count,
exact stack peak, and exact longest-path fuel claim.

Entries and imports are serialized in increasing stable ID order; import
operands use their resulting zero-based import ordinal. Forward branch targets
are absolute offsets within their own entry slice. The compatibility fingerprint
is the canonical package-v1 interface digest. Emission rejects values that do
not fit their specified wire widths and unsupported IR values rather than
truncating them. The resource report is a compiler claim, not an admission
decision: use the independent host analyzer in `tools.bvm_package` with explicit
firmware contracts and provisioning to validate emitted bytes. The emitter and
host analyzer share Python code-slice resource analysis and fingerprint
encoding; the C verifier remains independent.

## Compile a verified package or embedded instance

Put the interface, entry ABI, and native declarations in the trusted `.lizp`
source. Use keyword-based `defnative` to expose a C function:

```lisp
(interface 4100)
(entry-abi :default 0 () i32 thread 8)
(defnative sampling.set-period
  :args (u32) :returns i32 :c-function sampling_set_period
  :id 11 :effects nonblocking :binding adapter)
(import sampling)
(behavior setup (sampling.set-period 1000))
```

Keywords can appear in any order; unknown and duplicate keywords are errors.
`:kind` defaults to `native.function`, the only supported kind. Variable,
constant, and structured bindings are deferred. `:returns` is `void` or
one scalar type. The older positional `native` form still works for migration;
`--emit raw` continues to use its existing positional form.

`entry-abi` gives the public entry name, stable ID, argument types, result type,
execution profile, and an optional fuel ceiling, in that order. Use `:default`
only with ID `0`. If the ceiling is omitted, the generated C authority uses
the compiler's exact longest-path instruction count. Specify a ceiling when
firmware intentionally limits the budget for separately built behaviors.
`:binding adapter` generates a wrapper for a typed C function;
`:binding frame` links a handwritten wrapper. The C compiler still checks
the prototype in the trusted declarations header.

```sh
tools/lizpc tests/fixtures/native_setup/setup.lizp \
  --declarations sampling.h --embedded-instance bvm_behavior_setup \
  --grant 11 --grant 12 --grant 13 --grant 21 --out-dir generated
```

Instance output is the default. It requires both `--embedded-instance NAME`
and `--declarations HEADER`; `--emit instance` selects it explicitly.
`--emit package` remains the standalone-package workflow and requires
`--declarations`. For compatibility, `--emit package --embedded-instance NAME`
continues to produce an embedded instance (including with
`--trusted-embedded`). `--emit raw` is an explicit test-fixture workflow and
does not accept package build options.

`--declarations` is a portable relative C include spelling; absolute paths,
backslashes, empty components, and `.`/`..` traversal components are rejected.
The output directory receives `package.bvmp`, initializer-only `package.inc`,
deterministic portable `resources.json`, and declaration-derived
`bvm_manifest.h`/`bvm_manifest.c`. Lowering warnings, including lossy explicit
casts, are printed to standard error with source spans and do not enter artifacts.
No JSON input is needed. For verified output, firmware must explicitly grant
native IDs; declarations in a package's source do not grant permissions at
runtime. Verified output continues to require explicit native IDs and grants.

For a behavior built into firmware, instance output requires
`--embedded-instance bvm_behavior_<name>` and `--declarations HEADER`; pass
`--grant <id>` for each granted native. A behavior with
no `entry-abi` declarations may infer its sole no-argument default entry as
ID `0` in thread context; its result type comes from typed lowering and its fuel is the emitter's
exact bound. This applies to verified and `--trusted-embedded` output. An
explicit `(defentry-default () ...)` is also supported. Package builds without
`--embedded-instance` still require explicit `entry-abi` declarations, and
named entries still require declarations. If any entry ABI is explicit,
declare all entries explicitly. Keep the interface and native declarations.
Include the generated instance
header and pass the generated `struct bvm_behavior` by address to
`bvm_exec_inst()`. See [Hello World on Zephyr](../../samples/zephyr/hello/README.md).
For a named entry with no arguments, pass the header's generated
`BVM_BEHAVIOR_<NAME>_ENTRY_<ENTRY>` selector to `bvm_exec_inst_entry()`.
Selectors uppercase the names and turn hyphens into underscores; colliding
entry names are rejected. To link multiple embedded behaviors, generate each
in its own output directory with a distinct instance name.

`--trusted-embedded` is an explicit opt-in and requires
`--embedded-instance`. It checks the serialized package on the build host and
emits directly linked C descriptors; the resulting firmware must define
`BVM_TRUSTED_EMBEDDED`. In this mode, native declarations may omit `:id`.
The compiler assigns deterministic numeric IDs by sorting qualified native
names and skipping IDs explicitly reserved by declarations. Do not pass any
`--grant` when using automatically assigned IDs. Firmware-linked declarations
are trusted: imports actually used by the behavior are authorized by those
declarations. Unused declarations are not linked as native descriptors.
Explicit IDs remain valid and are reserved while assigning missing IDs.
Every declaration must still include both `:effects` and `:binding`, and the
host build checks the package against the declared native interface. The
`.bvmp` remains a host artifact and is not linked into firmware.

The Hello World and calculator samples each opt into trusted embedded mode in
their own `prj.conf`; this does not change a project-wide default. The
experimental [trusted embedded benchmark](../../samples/zephyr/controller/README.md)
uses the same option. Do not use this mode for separately supplied behavior
bytes; those require verified package admission and firmware grants.

Generated adapter bindings call the declared symbol through a parenthesized
function designator, so a function-like macro cannot replace the checked call.
The declarations header must provide full prototypes and the implementation must
be linked. A C binding symbol may serve multiple native IDs only when every row
uses the same binding kind and compatible C prototype: frame rows all share
`int (*)(struct bvm_native_stack *, void *)`; adapter rows must have identical
ordered scalar argument and result types. Generated parameters, locals and
internal names use the reserved `bvm_manifest_` prefix. Binding symbols must
also avoid C keywords and the standard-header external identifiers reserved by
[C11 N1570 §7.1.3 and §7.31](https://www.open-std.org/jtc1/sc22/wg14/www/docs/n1570.pdf).
This includes unsuffixed `<math.h>` names and their `f`/`l` precision variants,
the optional `<threads.h>` API, time functions, wide-character I/O, and future
`<complex.h>` names. C11 §7.31 future-library rules apply to the specified
families: `str`, `mem`, `wcs`, `is`, and `to` followed by a lowercase letter;
`atomic_` and `memory_` followed by a lowercase letter; and `cnd_`, `mtx_`,
`thrd_`, and `tss_` followed by a lowercase letter. `wmem` is not
blanket-reserved: only standard functions such as `wmemcpy` are rejected.
Unrelated application identifiers remain usable.

`FixtureExports` contains explicitly supplied scalar `Native` and
`ConstantExport` descriptors. The separate `intrinsics` are trusted fixture
wrapper descriptors for language operators, not source imports. An operation
that needs a runtime wrapper fails if the corresponding descriptor is absent
or its effects are incompatible with the entry profile. Fixture authors assign
all numeric IDs and effects. These Python objects do not provision wrappers,
grants or capacities and do not define or load a Phase 4 manifest. Entry
bindings supply source names, stable IDs and profiles; argument/result types
in the IR come from the source. Each behavior in one `lower_sources()` call
must have a distinct interface ID. Compile compatible revisions of the same
interface in separate calls. The Phase 3C C fixture must independently
declare the expected interface and native signatures.

Each file expands independently. File-level `(import namespace [as alias])`
and `(use namespace)` directives apply throughout that file. Importing exposes
qualified names in the namespace and its descendants. `use` exposes only the
direct exports of the selected namespace, with aliases supported for nested
qualifiers; repeated exposure of the same canonical export is not ambiguous.
An alias keeps the original qualifier available. Exposure that collides with a
reserved built-in or whose short name does not read as a symbol is rejected
(for example, `app.-1` is spellable only when qualified). Multiple non-reserved
candidates are diagnosed when the short name is used. Lexical variable and
private function bindings are resolved before unqualified fixture lookups in
their respective positions.
`type` is automatically available and exposed and cannot be aliased or
introduced as a short macro or export name; `app.type` remains accessible
qualified. The scalar compiler accepts only unqualified macro names and
rejects collisions with exposed exports, even if the exposure follows the
macro definition. These checks do not restrict the standalone 3A expander.
`u32`, `type.u32`, `u32.max` and `type.u32.max` refer to the same respective
type and limit. Alias and type spelling differences survive only in debug
locations, not in numeric bindings or instruction operands.

### Evaluation and typing

- Arguments, `let` initializers, and sequenced expressions evaluate
  left-to-right. `let` introduces all bindings together for its body
  (initializers see the outer scope). `setf` updates an existing cell of the
  exact type and yields the assigned value. Shadowing a variable creates a
  separate binding. Private functions use declaration parameters and behavior
  state, never caller locals. Calls evaluate all arguments once, even unused
  ones, and are inlined without recursion.
- A number literal takes a representable contextual integer type when one is
  implied by the expression, binding annotation, or signature, otherwise it
  defaults to `i32`. A variable's declared or inferred type is fixed. A
  private function has one signature, checked at its declaration even if
  unused: parameter types must follow uniquely from declared types or body
  constraints, not from call-site specialization or selecting a default
  signedness for an ambiguous parameter. For example, `(< x -1)` implies
  `i32`, `(< x #x80000000)` implies `u32`, and `(< x 0)` by itself leaves
  `x` ambiguous. An integer literal with no type context still defaults to
  `i32` and errors if it cannot fit. Results infer from the body if
  `:returns` is absent. Entries use the same typed parameter and result syntax.
- `if` tests and `and`/`or`/`not` operands must be Boolean (`t`/`nil`).
  `and`/`or` short-circuit left-to-right, with empty identities `t` and `nil`.
  A known `nil` operand of `and`, or `t` operand of `or`, fixes the result
  without changing which operands are reached at runtime.
  An `if` with no else is for effects and returns no cells. When used for a
  result, the two branches of a three-arm `if` must have the same type or both
  return zero cells. In an effect position, each branch discards any result.
  Non-final sequence expressions and a `:returns void` body are effect
  positions. Empty bodies and `(progn)` produce zero cells. `nil` is not
  `void`. The Phase 3A `when` still expands to a three-arm `if` with a `nil`
  alternative; use it in an effect position when its body is not Boolean.
- `+`, `-`, `*`, `/`, `=`, `/=`, `<`, `<=`, `>`, `>=` are binary, on equal
  concrete integer types. Literal-only computations can fold; scalar
  arithmetic with known overflow or a known zero divisor fails even in a
  branch that need not execute. Equal known `if` branches also make the result
  known without suppressing any observable effects of evaluating the condition
  and selected branch. The compiler does not propagate values through
  mutable slots or calls. A fixture runtime wrapper must check overflow,
  signed `i32.min / -1`, and zero divisors; division truncates toward zero.
  Explicit cross-signedness integer casts preserve the low 32 bits and warn
  unless proven lossless. A direct integer literal inside a cast is a
  mathematical integer and may explicitly truncate to the destination;
  casts of other expressions do not change how those expressions are typed.
- `defvar` accepts a pure constant scalar initializer and optional suffix
  `:type`. Initializers may use type limits, fixture constants, and constant
  scalar operations, not reads of state, calls to functions or fixture
  natives, or assignment. They become slot records, not startup code.
  State initializes once per instance; a default entry is not a constructor.
  Direct expressions make an implicit default; `defentry-default ()`
  declares an explicit one. They cannot coexist. Named-only behaviors are
  valid; every behavior needs at least one entry and exact fixture entry-name
  bindings. The default must have ID 0 and zero arguments.

### Phase 3C invariants

- `Behavior.entries` and `Behavior.imports` are in increasing numeric ID order.
  A `NATIVE` instruction carries the canonical descriptor; its wire operand
  will be that descriptor's **ordinal** in `Behavior.imports`. `Slot` order
  is the wire ordinal for `LOAD` and `STORE`. `PUSH` holds a typed `Cell`;
  use `Cell.bits` for the v1 bit encoding. `None` as a result type means
  **zero** result cells. It is never a wire type or a slot type.
- The initial stack is exactly the entry's arguments in declaration order
  (bottom first), and `HALT` sees exactly the entry's result vector. Every
  `JZ` consumes a Boolean; labels denote the next real instruction.
  Branches are forward only, both edges of a `JZ` are structurally
  possible, and all joins have equal ordered type vectors. There are no
  inter-entry calls. `Instruction.span.trace` records macro provenance;
  `inlined_from` records enclosing private call sites. Ignore these fields
  when encoding. Code lengths, offsets, exact stack/fuel and verifier
  scratch calculations are Phase 3C, as is independent admission.
- User state slots come first in declaration order and have a
  `persistent_name`. All remaining slots have `persistent_name=None`: one
  typed, zero-initialized backing cell for each lowered `let` binding or
  parameter (including entry parameters), with no slot reuse in 3B. A
  private slot enters the emitter's lexical environment only after its
  initializing store; every path to a private load has such a store in the
  current invocation. Entry arguments are spilled in reverse stack order
  before the body. Inlined callees see only their own private cells and user
  state. A fault may leave old bits in a private cell, but a later
  invocation cannot read those bits before its own initialization.
  `persistent_cells + private_cells == len(slots)` is the v1 data capacity
  claim, **not** a separate local area. The package verifier enforces typed
  slots, not source-level privacy or definite initialization. Those
  guarantees apply to compiler output, not to an arbitrary admitted package.
- At most 128 nested scalar expression/declaration or inlined expression
  levels, 32 active inlined calls and 100,000 lowering visits/IR instructions
  (including label pseudo-instructions) per behavior are supported. Package
  v1 can impose smaller limits, including 65,535 total encoded code bytes.

Runtime handles, typed event entries and fields, arrays, floats, other
integer widths, static configuration, production registries, and Zephyr
integration are not supported by this boundary.
