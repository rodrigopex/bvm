# BVM / Lizp — phased implementation plan

Work incrementally, with an executable artifact at each milestone. Do not start the full compiler or Zephyr integration before validating the portable VM contract. Each phase ends with a reproducible test report and explicit unresolved items. No estimated calendar dates; phases are dependency ordered, not promises.

## Phase 0 — Preserve evidence and establish baseline

The retained baseline is [`lizp-macro-experiment/`](lizp-macro-experiment/README.md) at commit `eeee879`. It includes the Python implementation, fixtures, test runner and comparison report. The SBCL lane was removed before that commit; paired reproduction is not available from the current tree and is not a gate for the Python path.

- From `lizp-macro-experiment/`, run `PYTHONDONTWRITEBYTECODE=1 python3 tests/run.py`. The retained baseline passed all 39 Python cases: 21 built-ins, 12 templates and 6 programmable. This is host evidence only; see the [archived report](lizp-macro-experiment/REPORT.md) for the earlier paired results and measurements.
- Retain the baseline in Git and leave the production migration and review of the reusable reader, macro tiers, fresh identifiers and evaluator to Phase 3.

**Gate:** the Python baseline is reproducible and the original comparison is documented with its limits. **Next:** Phase 1, starting with an ISA v0 contract and trusted host test vectors. The prototype does not establish the VM instruction encoding or runtime semantics.

## Phase 1 — ISA, assembler and portable C VM

- Freeze versioned ISA v0 for eight conceptual instructions (`HALT PUSH LOAD STORE DROP JMP JZ NATIVE`), widths, byte order, branch addressing, bool/i32/u32, arithmetic overflow/fault semantics and basic entry/stack/data layout. Single machine-readable spec if useful; generate/check C and Python constants.
- Implement a Python assembler/disassembler with labels and deterministic output; reject malformed operands, labels and out-of-range values. Implement a portable C VM with caller-owned buffers, synchronous execution, checked stack/data access, a native ABI returning logical result count, and explicit faults. Use the proposed `bvm_execute` signature only after documenting the signature choice. No Zephyr or Lizp parser.
- Test handwritten arithmetic, comparison, branching, persistent counter, native call and separate instances. Host C build with warnings and sanitizers where supported; no hidden heap. Document static buffer capacities and test failures.

**Gate:** assemble-disassemble-assemble round trip; exact instruction/stack traces and expected outputs; invalid opcode/operand/branch, bounds and native fault tests; no dynamic allocation in core; host sample builds and runs. Until the independent verifier exists, run only trusted host fixtures, including deliberately malformed test vectors. Do not expose a deployment path for unverified programs.

## Phase 2 — Independent verifier and resource contract

- Define package header, entry metadata, typed native signatures, capacities and interface fingerprint. Implement host CFG stack/type analysis and independent target verifier with bounded scratch; validate format, offsets/lengths, branches, stack effects, merge shapes, native IDs, entries and resource limits. Ensure overflow-safe size arithmetic.
- Define instruction fuel and inline profile restrictions (forward-only or proven bounded); do not infer termination merely from stack depth. Native effects/context declarations checked independently. Implement capacity rejection, invalid/default entry behavior, busy contract and fault cleanup.
- Add negative/malformed bytecode tests, differential host/target analyzer tests and fuzz/property tests where practical. Check verification doesn't allocate and malformed input cannot cause out-of-bounds reads/writes or unchecked native dispatch.

**Gate:** independently rejects corrupted package, signature/ABI mismatch, too-small stack/data/scratch, branch into operand, stack underflow/merge mismatch and disallowed effects; accepts valid sample at exact capacity; deterministic fault codes. Report verifier scratch separately. External code remains disabled until verification and trust policy adequate.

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

## Phase 7 — Bounded state machines, loops and sequential coordination

- Build state-machine macro library from tested patterns, group transitions per event, explicit state initialization/error policy. Boolean tree library may follow; RUNNING/resumption separate design, not implicitly provided.
- Define bounded `dotimes` runtime lowering vs explicit `unroll`; preserve static iteration/cost analysis and fuel, test nested loops and limits. Add `zephyr.sleep`, `zephyr.yield`, `zephyr.uptime`, `zbus.wait-msg` on typed observer; homogeneous first, heterogeneous only after narrowing semantics. Wait outputs/lifetimes and finite timeout/cancel contract.
- Optional dedicated thread adapter or caller's existing thread; no VM scheduler/continuations. Explicit priorities, C stack, queue capacity. Reject blocking native call in inline/workqueue profile. Test sleep, wait, timeout, cancellation, concurrent policy/monitor subscriptions, busy behavior and error status.

**Gate:** reactive state machine and blocking sequential behavior use same BVM core; execution profiles enforce limits; no target heap or implicit threads; report code growth vs unrolling and native stack overhead.

## Phase 8 — Safe runtime replacement

- Specify versioned artifact/package, ABI/entry compatibility and capability checks; fixed active/staging storage, optional rollback, idle-only synchronized activation. Validate exact capacities independent of package claims. Explicit reset/preserve/migrate persistent state; bounded validated migration if supported.
- Define failure atomicity for activation (not arbitrary native side effects), authentication/integrity, replay/version policy, storage/power-loss behavior appropriate to deployment. Do not accept untrusted updates until trust requirements are met. No added resources/subscriptions without reservation.
- Test invalid/truncated/stale/oversized updates, incompatible entry/schema, active execution, blocked/cancelled native wait, failed migration and rollback. Verify old program remains usable after rejected update.

**Gate:** replace behavior without firmware rebuild within preallocated capacity, preserve or reset state as declared, invalid update rejected safely; resource report includes staging/rollback. Production security claims only after actual validation.

## Phase 9 — Optional Zephlets plugin

- Generate general interface manifests and wrappers using existing Zephlets/nanopb tooling; integrate typed RPC and event bindings outside BVM core. Inspect actual `zephlet`, `ports_adapter_zbus`, `lua_zephyr` interfaces before changes. Use `tick.config`, ordinary named RPC fields and explicit bindings; timeout separate metadata.
- Port setup, policies and application example; validate `ui.blink` context safety and defer if needed; handle RPC errors. Compare C/Lua/BVM where meaningful, same semantics/workload. Keep generic Zbus samples/builds working without Zephlets.

**Gate:** plugin requires no core instruction or architecture changes; equivalent configuration/policy workflow tested; optional dependency proven by builds with plugin disabled.

## Phase 10 — Hardening and release

- Expand differential/property/fuzz tests, malformed package corpus, coverage and mutation testing where useful; document platform matrix. Evaluate native stack usage, memory, latency and resource bounds under worst expected workload. Audit heap absence and verifier scratch; document limitations and unsupported features.
- Finalize API/ISA versions, reproducible packaging, `lizpc` CLI, CMake/west integration, sample docs, diagnostics and migration policy. Release with explicit capability matrix and measurements. Reassess optimizations or new frontends only based on evidence.

**Gate:** reproducible host and supported target tests, reviewable limits, no unsupported security/determinism claims; examples and docs match implementation. No target support claimed for untested board/config.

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
