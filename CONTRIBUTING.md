# Contributing to BVM and Lizp

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/):
`type(scope): summary`. Use scopes such as `bvm`, `lizp`, or `zephyr`
when they identify the affected area.

```text
feat(lizp): infer default entry signatures
fix(bvm): preserve state after a rejected invocation
docs(zephyr): document the trusted embedded build
```

Mark a breaking public change with `!` and include a `BREAKING CHANGE:`
footer explaining what changed and how to migrate. Use a conventional PR
title when it will become the squash commit message.

## Releases

Use [Semantic Versioning](https://semver.org/) with Git tags of the form
`v0.MINOR.PATCH`. The project stays below `1.0.0` until the maintainers
explicitly decide to declare a stable public API. For now, release bumps
are minor or patch only:

- **Patch** (`0.1.0` → `0.1.1`): backward-compatible fixes.
- **Minor** (`0.1.1` → `0.2.0`): new public functionality or breaking
  public changes. Document any breaking change in the release notes.

Not every commit needs a release. A `BREAKING CHANGE:` footer does not
authorize a `1.0.0` release. The project release version is separate from
[ISA v0](spec/isa-v0.md) and [package v1](spec/package-v1.md); a project
version bump does not change the meaning of an existing wire format.
