# BVM / Lizp — phased implementation plan

Work incrementally, with an executable artifact at each milestone. Do not start the full compiler or Zephyr integration before validating the portable VM contract. Each phase ends with a reproducible test report and explicit unresolved items. No estimated calendar dates; phases are dependency ordered, not promises.

## Current phase

**Phase 2 — contract definition is the next active work.** Phase 0 is complete
and Phase 1 closed as a **host-only** milestone in `65a7741`, with review fixes
in `3766250`. Both commits are on `origin/main`. The verifier and package
format are not implemented. Start by documenting the package and typed
metadata over the frozen ISA v0; do not start the Lizp compiler, firmware
integration, or external loading.

The [Zephyr test workspace](README.md#set-up-the-zephyr-test-workspace) is
separate test infrastructure. A Zephyr Hello World build succeeded, but no
BVM Ztest adapter exists and Twister has not completed a QEMU run. This does
not change the host-only execution boundary.

## Roadmap and review policy

The [architecture update on main](https://github.com/rodrigopex/bvm/blob/5b0d997b074b378ae0985139805bfc28680ac607/PROJECT.md)
makes verified bytecode-only OTA replacement a first-class goal. Phase 2
defines the deployment package boundary, Phase 4 proves static provisioning
in ordinary C, and Phase 7 proves replacement before adding loops and
blocking coordination. The optional static configuration backend is a
separate track. It is not required for runtime configuration, Zbus, OTA, or
the BVM release.

Use the following implementation and review assignments. `Sol` is
`openai-subscribed/gpt-6.2-sol`, `Luna` is `openai-subscribed/gpt-6-luna`,
and every review uses `x_ai-subscribed/grok-4.7`. Efforts are written as
`medium`, `high`, and `xhigh`, as accepted by Delta.

| Phase or checkpoint | Execution model / effort, in order | Grok 4.7 / effort |
|---|---|---|
| 0 and 1 (already complete) | Luna `medium`: assemble the existing evidence per phase | `high` per retrospective; reopen only for a confirmed defect |
| 2A — package and resource contract | Sol `xhigh`: specify package semantics and hand-authored wire and rejection cases | `xhigh` before freezing |
| 2B — independent verification | Luna `high`: Python CFG analysis; Sol `xhigh`: independent C verifier and verify-before-execute integration | `xhigh` on the integrated change |
| 2C — evidence and closeout | Luna `high`: golden, boundary and differential tests; Sol `high`: verify the admission gate and resource report | `xhigh` |
| 3 — production Lizp | Luna `high`: reader and bounded macros; Sol `xhigh`: scalar semantics and typed lowering; Luna `high`: deterministic output and evaluator comparisons | `xhigh` |
| 4 — native configuration | Sol `high`: manifest, wrapper contract and C provisioning; Luna `high`: wrappers, samples and portable-first build integration | `high` |
| 5 — typed messages and events | Sol `xhigh`: descriptors, target layout and borrowed lifetimes; Luna `high`: adapters, wrappers and direct C tests | `xhigh` |
| 6 — Zbus integration | Sol `xhigh`: context, locking and bounded deferral; Luna `high`: samples, concurrency tests and measurements | `xhigh` |
| 7A — host replacement | Sol `xhigh`: define activation, compatibility and state contract, then implement it after design approval; Luna `high`: transition and failure-path tests | `xhigh` before implementation and at closeout |
| 7B — bytecode-only OTA | Sol `xhigh`: define trust policy and target admission/activation, then implement them after design approval; Luna `high`: target update workflow and rejection tests | `xhigh` before implementation and at closeout |
| 8 — bounded coordination | Sol `xhigh`: loop bounds, fuel, waits and cancellation; Luna `high`: macros, adapters and tests, including replacement during and after native waits | `xhigh` |
| 9 — optional Zephlets plugin | Luna `high`: inspect integrations, build the external adapter and test with and without it | `high` |
| 10 — hardening and release | Sol `xhigh`: audit correctness and resource bounds; Luna `high`: reproduce builds, expand coverage and document supported configurations | `xhigh` |
| S1–S3 — optional static configuration | See the independent track below | Grok at each checkpoint |

Give a read-only reviewer the exact revision or diff, applicable contract,
and reproducible test evidence. Fix each finding and add a regression case
where applicable, or document why it does not apply and get the reviewer's
agreement. Rerun affected checks and have Grok review the revised result.
Repeat until all findings are resolved. No phase closes, or dependent phase
starts, with open findings in its prerequisite gate. If Grok 4.7 is
unavailable, the gate waits; do not substitute another reviewer model.

## Phase 0 — Preserve evidence and establish baseline

The retained baseline is [`lizp-macro-experiment/`](lizp-macro-experiment/README.md) at commit `eeee879`. It includes the Python implementation, fixtures, test runner and comparison report. The SBCL lane was removed before that commit; paired reproduction is not available from the current tree and is not a gate for the Python path.

- From `lizp-macro-experiment/`, run `PYTHONDONTWRITEBYTECODE=1 python3 tests/run.py`. The retained baseline passed all 39 Python cases: 21 built-ins, 12 templates and 6 programmable. This is host evidence only; see the [archived report](lizp-macro-experiment/REPORT.md) for the earlier paired results and measurements.
- Retain the baseline in Git and leave the production migration and review of the reusable reader, macro tiers, fresh identifiers and evaluator to Phase 3.

**Gate met:** the Python baseline is reproducible and the original comparison is documented with its limits. The prototype does not establish the VM instruction encoding or runtime semantics.

## Phase 1 — ISA, assembler and portable C VM

1. Freeze the [ISA and host execution contract](spec/isa-v0.md). Keep an opcode/operand table in JSON and check the committed C header against it. Defer the package format, entry descriptors, typed verification and execution profiles to Phase 2.
2. Add a Python assembler/disassembler with deterministic labels and output, independently exercised by wire-format goldens and rejection tests. Add a C11 interpreter with caller-owned buffers, checked stack/data access, a frame-scoped native ABI and explicit faults.
3. Compile an assembled, embedded counter fixture into a host sample. Test exact outputs and stack effects, branches, persistent state, instance isolation and faults. Run the host build with warnings and with sanitizers where supported; record capacities and toolchain evidence.

**Gate:** assemble-disassemble-assemble round trip; exact instruction/stack traces and expected outputs; invalid opcode/operand/branch, bounds and native fault tests; no dynamic allocation in core; host sample builds and runs. Until the independent verifier exists, run only trusted host fixtures, including deliberately malformed test vectors. Do not expose a deployment path for unverified programs.

### Phase 1 validation — 2026-12-12

Working-tree implementation based on `ce35d84`; Darwin arm64, Apple Clang
21.0.0, CMake 4.4.5, Python 3.15.2. All command sequences exited 0.

- `cmake -S . -B build/host -DCMAKE_BUILD_TYPE=Release && cmake --build build/host && ctest --test-dir build/host --output-on-failure`: 4/4 passed, none skipped (ISA header, assembler, runtime, embedded counter).
- `cmake -S . -B build/sanitized -DCMAKE_BUILD_TYPE=Debug -DBVM_SANITIZERS=ON && cmake --build build/sanitized && ctest --test-dir build/sanitized --output-on-failure`: 4/4 passed, none skipped, with ASan and UBSan.
- `./build/host/bvm_counter`: independent persistent counters, both branch outcomes and checked addition overflow. The runtime test checks exact stack/data checkpoints and native frame order, busy rejection, and fault cleanup.
- The [README CLI round trip](README.md#build-and-run-on-a-host), through `cmp`, matched all 49 bytes of the counter image. The sample reserves 12 B of operand cells and 4 B of persistent state per instance, excluding instance metadata, code, bindings and native C stack.
- `cmake -S . -B build/core-only -DBUILD_TESTING=OFF && cmake --build build/core-only`: built the library without Python discovery. The sandbox blocked a temporary Xcode cache write during clean archive builds; the archive step still succeeded. `nm -u build/host/libbvm.a` showed no undefined symbols in the release core object.
- `cd lizp-macro-experiment && PYTHONDONTWRITEBYTECODE=1 python3 tests/run.py`: 39/39 retained Python cases passed, none skipped.

No BVM firmware build, board execution, or target flash/RAM/stack/latency
measurements. The Phase 1 gate is met for the host milestone only.

Review follow-up: regression tests now pin the VM size and forward-branch
boundaries. They also pin an intentional Phase 1 difference: disassembly
rejects a branch into an operand regardless of whether the VM would take it.
The independent verifier must validate every branch target, including those
not taken in a particular execution. C review cleanups do not change the ISA
or establish MISRA compliance.

On `3766250`, the Release and ASan/UBSan host suites passed 4/4 checks each.
`PYENV_VERSION=zephyr python3 -B zephyr-test/test_setup.py` passed four offline
bootstrap checks. The earlier Zephyr v4.5.0 `qemu_cortex_m3` Hello World smoke
build produced an ELF with minimal libc; the Twister run stopped before QEMU
with `AF_UNIX path too long`. Retry Twister with a shorter temporary
directory before claiming emulator results. Neither smoke check executes BVM.

## Phase 2 — Independent verifier and resource contract

1. **2A — contract.** Document and freeze the package header, versioning, entry metadata,
   slot and native types, interface fingerprint, and units for capacities
   and scratch. Define which metadata is trusted and which claims are
   recomputed. Specify default/missing entry behavior, native effects and
   execution profiles, fuel, and fault cleanup. Keep the existing eight v0
   opcodes and forward-only subset unless a separate decision justifies a
   change. Stack-depth analysis is not a termination check.
   Define stable numeric identities, the boundary with firmware-owned
   capabilities and capacities, and the lifetime of verified bytes and
   bindings. Keep transport, authentication, and activation out of 2A.
2. **2B — implementation.** Implement the host CFG stack/type analysis and the independent portable C
   verifier. Decode the whole instruction stream and validate all branch
   targets, even untaken ones; check offsets and lengths with overflow-safe
   arithmetic. Verify entry points, native IDs and signatures, stack effects
   and merge shapes, profile restrictions, and resource limits with bounded
   caller-supplied scratch. Reject before execution.
3. **2C — validation.** Test valid packages at exact capacity, insufficient capacity for otherwise
   valid packages, and malformed or incompatible packages. Add differential
   host/target-analysis tests and fuzz/property tests where practical.
   Check that verification neither
   allocates nor permits out-of-bounds access or unchecked native dispatch.
   Keep the host suite as the gate; any later Zephyr test adapter must reuse
   the portable contracts without adding a core dependency.

**Gate:** independently rejects corrupted package, signature/ABI mismatch, too-small stack/data/scratch, branch into operand, stack underflow/merge mismatch and disallowed effects; accepts valid sample at exact capacity; deterministic fault codes. Report verifier scratch separately. Keep deployment update admission disabled until the authentication and verification checks in 7B are validated.

## Phase 3 — Production Lizp frontend and scalar compilation

- Review the prototype reader, syntax, macro tiers, fresh identifiers and evaluator before reusing them; verify provenance where needed. Promote the reusable Python reader, syntax and macros into `frontends/lizp`, retain the Python baseline and historical comparison report, and keep the reusable API separate from the CLI. Add source spans and preserve identity-based fresh names, quoted data and scope-aware traversal.
- Support built-ins, templates and the measured programmable subset in stages. Add finite expansion, recursion, evaluator-step and AST/value budgets; no unrestricted host eval. Keep all 39 baseline cases runnable. Document any deliberate production semantic changes and test them separately.
- Implement declaration collection, lexical scope, types, literals, persistent variables, `let`, `if`, `progn`, `setf`, inlined functions (args evaluated once), typed IR and compilation to ISA. Support behavior default/explicit/named entries; no auto-execution. Compiler computes stack/data/local requirements and generates static C/H, resource report and bytecode. Reject unsupported forms/ambiguity/duplicate entries.
- Use reference evaluator for independent differential tests; align its fixed-width semantics before using as oracle. Compare return values, persistent state and native call traces. Add nested branches, macro composition and errors with source/expansion trace.

**Gate:** compile a scalar behavior with multiple entries; invoke from portable C; exact capacities verified; deterministically generated output; regression suite passes; no target macro runtime. Suggested commit after migration: `feat(lizp): establish compiler frontend using validated macro engine`.

## Phase 4 — Native interoperability and configuration MVP

- Freeze manifest schema, typed native registry and stable IDs/fingerprint. Support manually registered ordinary C functions; generated or handwritten typed wrappers, checked argument/result stack effects, errno as normal result. Validate unknown functions, type/range/arity mismatch, stale manifest, native fault and output capacity.
- Implement multiple returns when needed, explicit status propagation/handling and native execution flags. Compile standalone `setup` behavior calling `sampling.set-period`, `sampling.set-threshold`, `sampling.start`; named profiles. No Zephlets, Protobuf or OS requirement.
- Document configuration failure semantics (partial side effects, no hidden rollback). Add host sample and basic Zephyr build port/CMake custom command once portable tests pass.
- Provision native bindings, VM storage and capabilities in ordinary C. Keep a deterministic standalone package separate from its optional generated C embedding so later deployments can update the behavior without changing firmware-owned resources.

**Gate:** runtime configuration of native component without changing firmware C logic; native errors observable, generated C wrapper and resource report correct; host and available Zephyr sample build/run; no new core dependency. Exact RAM/flash/native stack measured if target available.

## Phase 5 — Structured messages and typed event entries

- Generalize descriptor infrastructure from `lua_zephyr` after inspecting source and license. Manual C descriptors plus nanopb-generated adapter; stable field IDs, offset/size/type/presence/cardinality validation, nested layouts as justified. Reject unsupported dynamic/callback/repeated/oneof fields. Avoid unsafe casts and wire conversion; use typed locals or checked memcpy.
- Implement typed input context, descriptor binding and field access native words; compile `on source (ev)` as entry only. Generated C event wrappers; direct C callback demonstration before Zbus. No new opcode, no heap, no retained borrowed event. Define immutable/borrowed inputs and outputs.
- Validate wrong schema/size/field/type, unbound source, duplicate event declaration, use-after-invocation prevention and multiple entries sharing persistent state. Check target layout rather than host layout assumptions.

**Gate:** direct native typed event invokes behavior, accesses only requested fields and updates state; invalid descriptor rejected; exact target layout/workspace explicit; no subscription or scheduling implied.

## Phase 6 — Zbus first-class integration and reactive policies

- Export typed channels and observers through common registry. Implement `zbus.pub`, `zbus.read` and explicit listener bindings using actual Zephyr APIs. First sample sensor -> fan command, then thermostat hysteresis and persistent counter. Account for publish errors before state transition. No Zephlets dependency.
- Enforce inline context safety (locks, recursion, ISR, bounded CPU), one active invocation per instance; observable busy/overflow behavior. Add deferred work with fixed queue/copy if inline unsafe; no blocking shared worker. Validate publisher context, ordering, simultaneous publishers and recursive callbacks. Document loss/coalescing policy.
- Compare native C equivalent vs BVM sample using same workload: target flash, static RAM, VM buffers, native stack, latency/throughput and error behavior. Report build config/board/compiler and methodology; no invented performance targets.

**Gate:** Zbus event drives typed behavior without dedicated thread when safe; deferred path bounded and correct; repeated and concurrent events handled per contract; allocation and timing evidence or explicit target blocker. This is first meaningful general-purpose demo.

## Phase 7 — Verified runtime replacement and bytecode-only OTA

1. **7A — host activation proof.** Use trusted host fixtures only, including intentionally invalid test packages; this checkpoint does not admit deployment updates. Use the Phase 2 package and verifier with fixed active and staging storage and optional reserved rollback storage. Define compatibility with stable entry signatures, the native ABI, capabilities and preallocated resources. Serialize activation at idle with no outstanding borrowed references. Start with explicit state reset; add preservation or bounded migration only under a defined compatibility contract. Activation failure leaves the active program and its persistent state unchanged; it does not roll back arbitrary native side effects.

   **7A gate:** on the host, activate a compatible artifact at the reserved capacity and show the declared state policy takes effect. Reject truncated, malformed, oversized, incompatible and busy updates and show the active program and state are unchanged and the program remains invocable. If migration or rollback is supported, verify failed migration leaves the active program and state unchanged and test rollback success and rejection. Report active, staging and any rollback storage separately.

2. **7B — target OTA proof.** Define authentication and integrity, replay/version policy, and storage and power-loss behavior for the supported deployment. Keep transport outside the BVM core. The update may change policy, not the firmware's channels, observer bindings, or reserved capacities. Do not admit untrusted updates before authentication and verification are validated.

   **7B gate:** on the target, deliver a separately compiled package and show that it changes observable behavior within reserved capacity at idle, applies the declared state policy, and leaves firmware, boot session and native bindings unchanged. Test rejection of unauthenticated, stale or replayed, truncated and incompatible updates and recovery under the declared storage and power-loss policy. Rejected updates leave the active program and state unchanged. Report active, staging and any rollback storage separately. Make no production security claims beyond actual validation.

Phase 7 uses the bounded, nonblocking subset. It does not depend on the static backend or Phase 8. If target evidence is blocked, leave 7B open and record the blocker. A closed 7A and the earlier applicable gates unblock Phase 8; an open 7B still blocks OTA release and any claim of target replacement support.

## Phase 8 — Bounded state machines, loops and sequential coordination

- Build state-machine macro library from tested patterns, group transitions per event, explicit state initialization/error policy. Boolean tree library may follow; RUNNING/resumption separate design, not implicitly provided.
- Define bounded `dotimes` runtime lowering vs explicit `unroll`; preserve static iteration/cost analysis and fuel, test nested loops and limits. Add `zephyr.sleep`, `zephyr.yield`, `zephyr.uptime`, `zbus.wait-msg` on typed observer; homogeneous first, heterogeneous only after narrowing semantics. Wait outputs/lifetimes and finite timeout/cancel contract.
- Optional dedicated thread adapter or caller's existing thread; no VM scheduler/continuations. Explicit priorities, C stack, queue capacity. Reject blocking native call in inline/workqueue profile. Test sleep, wait, timeout, cancellation, concurrent policy/monitor subscriptions, busy behavior and error status.
- Extend the replacement tests for an active native wait, cooperative cancellation, borrowed-input lifetime and activation after return to idle. Do not force termination of a running native call.

**Gate:** reactive state machine and blocking sequential behavior use same BVM core; execution profiles enforce limits; no target heap or implicit threads. Replacement rejects activation while a native wait or borrowed invocation input is live; cooperative cancellation returns control and activation is permitted only after idle, without forced termination. Report code growth vs unrolling and native stack overhead.

## Phase 9 — Optional Zephlets plugin

- Generate general interface manifests and wrappers using existing Zephlets/nanopb tooling; integrate typed RPC and event bindings outside BVM core. Inspect actual `zephlet`, `ports_adapter_zbus`, `lua_zephyr` interfaces before changes. Use `tick.config`, ordinary named RPC fields and explicit bindings; timeout separate metadata.
- Port setup, policies and application example; validate `ui.blink` context safety and defer if needed; handle RPC errors. Compare C/Lua/BVM where meaningful, same semantics/workload. Keep generic Zbus samples/builds working without Zephlets.

**Gate:** plugin requires no core instruction or architecture changes; equivalent configuration/policy workflow tested; optional dependency proven by builds with plugin disabled.

## Phase 10 — Hardening and release

- Expand differential/property/fuzz tests, malformed package corpus, coverage and mutation testing where useful; document platform matrix. Evaluate native stack usage, memory, latency and resource bounds under worst expected workload. Audit heap absence and verifier scratch; document limitations and unsupported features.
- Finalize API/ISA versions, reproducible packaging, `lizpc` CLI, CMake/west integration, sample docs, diagnostics and migration policy. Release with explicit capability matrix and measurements. Reassess optimizations or new frontends only based on evidence.

**Gate:** reproducible host and supported target tests, reviewable limits, no unsupported security/determinism claims; examples and docs match implementation. No target support claimed for untested board/config.

## Independent track S — exploratory Lizp static configuration

Reuse the reviewed Phase 3 Python reader, AST, macro engine and bounded
evaluator as needed. Keep component graph semantics separate from behavior
IR. The static-only output is C preprocessor macros, optionally with a
host-only normalized graph. Native C owns instantiation, memory and bindings:
no generated runtime parser, registry, allocation or automatic subscription.
The behavior pipeline must build and run with this track disabled.

| Checkpoint | Execution model / effort | Gate | Grok 4.7 / effort |
|---|---|---|---|
| **S1 — portable proof of concept** | Sol `high`: settle minimal schema and graph rules; Luna `high`: implement `defcomponent`, nested `component`, `:compatible`, defaults, validation, scalar arrays and header generation | Real portable C builds a multi-instance sample using path, label, property, count, enumeration and array macros, without BVM or Zephyr. Pin deterministic output and test token escaping, identifier collisions and empty arrays. | `high` |
| **S2 — references and elaboration** | Sol `high`: define typed `ref` resolution and overlay order; Luna `high`: implement ordered reference arrays, forward references, bounded macros and compile-time evaluation, property-replacement overlays and diagnostics | Reject ambiguous, missing and wrong-domain references; validate the finalized graph. Quoted reference data is not executed. | `high` |
| **S3 — observer configuration** | Sol `xhigh`: validate actual Zbus observer and storage contracts; Luna `high`: implement a sample and collect developer feedback | Generate observer provisioning macros against existing C- or Protobuf-defined channels. Native C instantiates and binds observers; no behavior subscription or OTA dependency is implied. Keep syntax and APIs exploratory until validated. | `xhigh` |

S1 starts only if the shared frontend is ready and work will not delay the
runtime roadmap. S3 reuses Phase 6's native integration; Phase 6 does not
depend on S3. Devicetree/Kconfig replacement, complex overlays and additional
provisioning backends are outside this experiment.

## Cross-phase tracking

| Area | Required evidence |
|---|---|
| Semantics | Golden AST, typed IR, independent evaluator and runtime result tests |
| Native ABI | Stack effect, logical result count, error and type tests |
| Verifier | Independent malformed-bytecode and capacity tests |
| Memory | Static buffers, verifier/workspace/queue/native stack separately reported |
| Context | Lock/ISR/blocking profile and serialization tests |
| Integration | Host build first; Zephyr native simulation/board as available |
| Macros | Original 39 cases, budgets, capture avoidance, diagnostics |
| Runtime updates | Compatibility, idle, rejection, state policy and trust checks |

At each gate record date, source revision, toolchain/board/configuration, commands, pass/fail/skip counts, resource measurements, unresolved decisions and next phase. Proposed signatures and estimates are not measured facts. If a phase is blocked, document the smallest reproducible blocker and continue only independent work.
