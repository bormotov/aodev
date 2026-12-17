# Repository architecture and reference

[Shared rules](../AGENTS.md) cover the HTTP boundary, deployment model and change workflow.
Keep architecture decisions and ADRs in `docs/`.

## Reference by task

- [CLI, backend settings and managed configuration](configuration.md), [example TOML](aodev.example.toml) and [data directories](data-directories.md)
- [Session messages, failures and chat commands](sessions.md)
- [Memory, recall and save events](memory.md) and [built-in documentation](documentation-memory.md)
- [Agent, Skill and project APIs](server-resources.md) and [integrations](integrations.md)
- [Built-in agent tool surface](tool-surface.md)
- [Workspace tools and change plans](workspace-tools.md)
- [Storage migrations and recovery](storage-migrations.md)
- [WebUI behaviour](web-ui.md) and [design guidelines](ui-guidelines.md)
- [Development commands and conformance profiles](testing.md)

## Repository layout

Both toolchains are rooted at the repository root, so `uv ...` and `cargo ...` work from anywhere in
the tree without `cd`. The root holds only manifests and config; all code lives in subdirectories.

```
.
├── AGENTS.md
├── justfile                  # task runner: thin wrappers over uv/cargo
├── pyproject.toml            # uv workspace root (virtual: package = false)
├── uv.lock
├── .python-version
├── Cargo.toml                # cargo workspace root (virtual)
├── Cargo.lock
├── rust-toolchain.toml
├── rustfmt.toml
├── .cargo/config.toml        # `cargo xtask` alias
├── openspec/                 # specs and change proposals (source of intent)
├── api/                      # THE CONTRACT, language-neutral
│   ├── openapi.yaml
│   ├── schemas/              # JSON Schemas for shared payloads/events
│   └── conformance/          # black-box tests (uv member), run against any implementation by URL
├── web/                      # WebUI; depends only on api/openapi.yaml
├── py/packages/              # Python MVP (uv workspace members)
│   ├── core/                 # domain models, agent loop; no I/O, no web framework
│   ├── inference/            # inference backend adapters
│   ├── store/                # sessions + memory persistence
│   └── server/               # HTTP layer implementing api/openapi.yaml; composition root
├── rs/                       # Rust cluster (cargo workspace members)
│   ├── crates/{core,inference,store,server}/
│   └── xtask/                # Rust-specific dev tooling
├── devtools/                 # Python dev tooling (uv member, not part of the product)
├── scripts/                  # one-off scripts and launchers
└── docs/                     # architecture notes, ADRs
```
