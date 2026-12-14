# Lizp Static Configuration and Component Semantics

This is the authoritative design for Lizp static configuration. See [PROJECT.md](PROJECT.md#11-optional-lizp-static-configuration-backend) for its place in the project and [TYPE_SYSTEM.md](TYPE_SYSTEM.md) for the shared type system. The backend remains optional, deferred, and not implemented; this decision does not change the [current implementation phase](PLAN.md#current-phase).

## 1. Objectives

Lizp describes typed software components and their relationships. The host compiler elaborates and validates them at build time and emits C preprocessor macros only. Native C chooses storage, instantiates and initializes components, and owns execution. No target configuration parser, registry, VM, or additional allocation is required. Use familiar Devicetree conventions where they help; Lizp does not replace Devicetree or Kconfig.

Static configuration is independent of BVM and runtime behavior. Runtime abstractions, contracts, events, and runtime instantiation are outside this decision, pending BVM assessment.

## 2. Schemas, instances, and hierarchy

`defcomponent` declares a schema; `component` declares an instance; `:compatible` selects its schema. Unknown properties on typed components, incompatible values, and required properties missing from the final configuration are errors. Property types use the shared Lizp type system. Proposed schema attributes are `:default`, `:required`, `:min`, `:max`, `:min-len`, `:max-len`, and `:description`; their detailed constraint semantics are open.

```lisp
(defcomponent sampling.sensor
  (period-ms u32 :default 1000)
  (buffer-size u32 :required t))

(component sensors
  (component indoor
    :compatible sampling.sensor
    :label indoor
    :period-ms 500
    :buffer-size 256)
  (component outdoor
    :compatible sampling.sensor
    :label outdoor
    :buffer-size 1024))
```

Typed components and untyped groups can have children. Names are unique among siblings; labels are globally unique. Grouping components do not imply native C objects.

## 3. Schema inheritance

`:extends` selects a single parent schema. A derived schema satisfies references expecting its parent, transitively. This is schema inheritance, not runtime object-oriented inheritance. Abstract schemas are not supported initially; multiple inheritance and multiple compatibility declarations are deferred.

```lisp
(defcomponent network.interface
  (rx-buffer-size u32 :default 2048)
  (tx-buffer-size u32 :default 2048))

(defcomponent network.ethernet
  :extends network.interface
  (device dt.node :required t)
  (mtu u16 :default 1500))

(defcomponent network.cellular
  :extends network.interface
  (device dt.node :required t)
  (apn string :required t))
```

**Proposed inherited-property rules:** allow adding properties, overriding defaults, strengthening constraints, and making an optional property required. Prohibit changing inherited property types, removing inherited properties, weakening constraints, and making a required property optional. These rules are not finalized.

## 4. Composite components

A schema can declare children. Its property values are immutable compile-time lexical bindings available to those declarations. Each instance elaborates a separate subtree. `&self.queue` refers to a child of that instance, not to a runtime object.

```lisp
(defcomponent sampling.service
  (device dt.node :required t)
  (period-ms u32 :default 1000)
  (queue-size u32 :default 16)

  (component queue
    :compatible messaging.queue
    :capacity queue-size)

  (component timer
    :compatible kernel.timer
    :period-ms period-ms)

  (component reader
    :compatible sampling.reader
    :device device
    :queue &self.queue
    :timer &self.timer))

(component indoor
  :compatible sampling.service
  :label indoor
  :device &dt.label.temp0
  :period-ms 500)
```

The example assumes the corresponding native schemas and Devicetree exports are available. Proposed rules: derived schemas inherit child declarations, duplicate children do not silently merge, and nonterminating recursive composition is rejected. Precise `self` binding in nested scopes and customization of inherited children are open.

## 5. References and visibility

`&comp.label` selects a globally labeled component. A dotted path after the label traverses child names: `&comp.indoor.queue` selects `queue` under `indoor`. With `(use comp)`, it can be written `&indoor.queue`. This does not introduce implicit name or path searches. Inside a composite, `&self.child` uses the instance as the starting point.

All internal components are externally accessible. There is no public/private modifier. Accessibility does not promise that a child path is stable across library versions; libraries can document paths they intend to keep stable.

Typed references check the target's schema and transitive inherited compatibility. For example, an `(array (ref network.interface))` can refer to `network.ethernet` and `network.cellular` instances. A reference expresses a relationship, not necessarily an initialization dependency or a C pointer.

## 6. Compile-time property access

`comp.prop` is the agreed syntax for retrieving another component's property at compile time. It is separate from descendant reference syntax. The target property's schema determines the result type. Whether to include it in the initial compiler remains open.

```lisp
(use comp)

(component ethernet
  :compatible network.interface
  :label eth
  :rx-buffer-size 2048)

(component storage
  :compatible memory.buffer
  :size (* (comp.prop &eth :rx-buffer-size) 2))
```

The resulting size is `4096`. The proposed evaluator supports forward dependencies, reads final effective values, and rejects circular property evaluation. General graph queries such as `comp.count` and `comp.sum` remain deferred.

## 7. Overlays

External and nested overlays explicitly change existing components instead of merging duplicate declarations. The final configuration must satisfy its schemas. In the examples below, the external overlay needs `(use comp)`; in the nested version, `&self.timer` selects the same timer.

```lisp
(use comp)

(component indoor
  :compatible sampling.service
  :label indoor
  :device &dt.label.temp0
  :period-ms 500)

(overlay &indoor.timer
  :period-ms 250)
```

```lisp
(component indoor
  :compatible sampling.service
  :label indoor
  :device &dt.label.temp0
  :period-ms 500
  (overlay &self.timer
    :period-ms 250))
```

**Proposed rules:** override existing properties or supply missing declared properties; replace arrays as a whole; preserve component names, labels, and compatibility; defer component or property deletion and array append. Multiple overlays must apply in a deterministic order. Derived-schema overlays for inherited children are proposed, not finalized.

**Proposed precedence, lowest to highest:**

1. Base schema defaults.
2. Derived schema defaults and overrides.
3. Component instance properties.
4. Nested instance overlays.
5. External application overlays.

Ordering within each layer and the placement of schema-level child overlays are open. Under the proposed evaluation model, property expressions observe final effective values. An overlay on a parent property therefore affects children that derive values from it, unless a child property is itself overridden.

## 8. Component status

Every component has a built-in `:status` property of type `comp.status`, defaulting to `comp.status.okay`. The built-in enum is equivalent to:

```lisp
(defenum comp.status okay disabled)
```

Use `:status comp.status.disabled` or expose the enum members with `(use comp.status)`:

```lisp
(use comp)
(use comp.status)

(overlay &indoor
  :status disabled)
```

Status does not accept strings such as `"okay"` and `"disabled"`. The proposed built-in Boolean `:enabled` is withdrawn; schemas may still define their own application-specific Boolean `enabled` properties.

**Proposed hierarchical semantics:** a disabled parent makes all descendants effectively disabled, regardless of their declared status. For example, a child declaring `okay` under a disabled group would have effective status `disabled`. Disabled components remain in the graph, and references to them would remain valid because references do not necessarily imply operational dependencies. Propagation, validation of disabled components, and reference validity still require approval.

## 9. Elaboration and C output

Proposed host compiler pipeline:

1. Read source files and resolve imports.
2. Expand macros and evaluate independent compile-time constants.
3. Resolve schemas, types, and inheritance.
4. Construct component identities and expand composites.
5. Resolve overlays and effective property expressions.
6. Resolve references and validate the final graph.
7. Generate a C preprocessor header.

Resolve the scheduling of property-dependent expressions and composite expansion before implementation. The normalized graph is host-side only.

Illustrative C accessors, not a finalized API:

```c
LZ_COMPONENTLABEL(indoor)
LZ_PROP(node_id, period_ms)
LZ_COMPONENT_EXISTS(node_id)
LZ_COMPONENT_HAS_STATUS_OKAY(node_id)
LZ_FOREACH_STATUS_OKAY(compatible, fn)
```

The header contains configuration macros, not C object instances. Native C decides how to use them and owns allocation, initialization, and execution. No BVM dependency is introduced.

## 10. Open design questions

- Final inherited-property overrides and constraints; inheritance and customization of internal declarations.
- Nested `self` scope and validation of recursive composition.
- Initial availability of `comp.prop` and dependency evaluation, including interaction with composite expansion.
- Overlay precedence, within-layer ordering, schema-level overlays, and permitted modifications.
- Effective hierarchical status, validation of disabled components, and references to them.
- Devicetree and Kconfig integration; build-system integration and diagnostics.
- Generated C API, identifier encoding, and iteration order.
- Initialization dependencies, modeled separately from ordinary component references.

**Describe the architecture in Lizp. Instantiate the components in C.**
