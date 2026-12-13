# Working in aodev

An agent platform exposed as an **HTTP API**. Clients (a WebUI first, native apps later) are thin
and talk only to that API.

Core concepts, identical in every deployment shape:

- **Session**: a conversation/run context with history.
- **Agent**: configuration plus an agent loop that drives a session.
- **Memory**: persistent knowledge available to agents across sessions.
- **Inference backend**: a pluggable provider of model completions (local or remote).

Python (`py/`) is the active single-host MVP. Rust (`rs/`) is the cluster skeleton.

They are **independent implementations** sharing a contract, not shared code. No Python code runs inside
the cluster, and the Rust code does not import Python. Do not add cross-language FFI or a shared runtime.

## Working agreements

- Read the relevant `openspec/` change and the `api/` contract before coding. Do not invent API
  behaviour that is not in the contract; propose a contract change instead.
- Keep changes small and scoped to one concern. Do not refactor unrelated code in the same change.
- Every behaviour change needs a test. Contract-visible behaviour needs a conformance test.
- Run lint and tests for every project you touched before declaring work done.
- Do not add a dependency without a one-line justification in the change description. Prefer the
  standard library and what is already in the lockfile.
- Never commit secrets, model weights, or local data directories. Configuration comes from environment
  variables or git-ignored config files.
- Do not edit generated files by hand; change the source and regenerate.
- If unsure whether something belongs in `api/`, `core`, or an adapter, ask or write an ADR in
  `docs/` instead of guessing.

## Single-host and cluster design

To the user, one node and a cluster are the same product. A single host is just a deployment where
the "node" dimension is trivial.

Therefore, in the API contract and in domain models:

- Sessions, agents, memory and inference backends are **first-class, node-agnostic** resources.
- "Node" and "node resources" are an **additive, optional dimension**, never a prefix of resource
  paths and never required in request bodies. Example: a backend resource may carry an optional
  `node` field, absent or `"local"` on a single host.
- Do not bake "this is one host" assumptions into the contract (global singletons, local file
  paths as identifiers, host-scoped IDs). Resource IDs are opaque strings.
- Do not bake cluster concepts (scheduling, placement, leader election) into the contract unless
  they are optional extensions.
- A feature that only makes sense on a cluster (e.g. placement) goes into a clearly marked optional
  API section; the Python MVP may simply not implement it.

## Repository layout

Run uv, cargo and just from the repository root. Before editing a component, read its
local instructions even if your working directory is elsewhere. Paths in prose are
relative to the repository root unless indicated otherwise.

| Area | Instructions and scope |
|---|---|
| `api/` | [API](api/AGENTS.md) covers OpenAPI, shared schemas and HTTP conformance |
| `py/` | [Python](py/AGENTS.md) covers uv, package dependencies and logging |
| `py/packages/store/` | Also read [storage](py/packages/store/AGENTS.md) for persistence and migrations |
| `rs/` | [Rust](rs/AGENTS.md) covers cargo, crates and xtask |
| `web/` | [WebUI](web/AGENTS.md) covers routing, components and visual checks |
| `openspec/` | Read the applicable specs and active change for product intent |
| `docs/` | [Architecture and reference index](docs/architecture.md) includes the full tree and ADR location |

- `api/` is the only thing shared between implementations. Nothing else is imported across
  `py/`, `rs/` and `web/`.
- `.venv/` and `target/` live in the root and are git-ignored. Each language has exactly one
  lockfile; commit `uv.lock` and `Cargo.lock`.
- Adding or growing the cluster happens inside `rs/`. It must not require moving or renaming
  anything that already exists.
- Keep the root thin. Do not put source code, data, or ad-hoc scripts in the root.

Both implementations follow the same dependency direction. The server composes core,
inference and store. Inference and store depend only on core within the product.
Core uses interfaces and has no web framework, database driver or inference SDK.
The WebUI uses the HTTP contract only.

## Contract-first workflow

1. Behaviour changes start in `openspec/` (proposal, then spec, then tasks).
2. If the change affects the HTTP surface, update `api/openapi.yaml` (and `api/schemas/`) **first**.
3. Add or update tests in `api/conformance/`.
4. Implement in `py/` (and later `rs/`) until conformance passes.
5. Update `web/` types/client from the contract; never hand-write API types that the contract can generate.

Keep conformance tests HTTP-only and gate optional features by capability.
Specify streaming transports and event schemas in `api/` before implementation.

- Evolution inside `v1` is additive only: new response fields, event types and content part types MAY
  be added; clients MUST ignore unknown ones.
- Request bodies are strict (`additionalProperties: false`); unknown request fields are rejected.
- A breaking change requires a new API version (e.g. `/v2`), not a change within `v1`.

Run `just api-lint` for contract changes. See [API checks](api/AGENTS.md) for generation steps.

## Development tooling

| Need                                                              | Place                                     |
|-------------------------------------------------------------------|-------------------------------------------|
| Task entry points for humans and CI                               | `justfile` (thin; real logic elsewhere)   |
| Language-neutral dev tooling (client generation, fixtures, env)   | `devtools/` (Python, uv member)              |
| Tooling that needs Rust code or is tightly bound to cargo         | `rs/xtask` (`cargo xtask <cmd>`)          |
| Throwaway one-off scripts                                         | `scripts/` (use PEP 723 inline deps if they need packages) |

Do not duplicate the same tool in Python and Rust. If it is language-neutral, it lives in `devtools/`.
Product code never imports `devtools` or `xtask`.

### Terminology

"tool" always means an agent tool: a function the model can call (`ToolCall`, `ToolSpec`,
`ToolRegistry`, `StubTool`, `aodev_core.tools`). Development tooling is "devtools" and lives in
`devtools/` (Python) or `rs/xtask` (Rust-specific). Do not use "tool" for development tooling.

## Checks and workflows

Use `just --list` for entry points. Start with `just sync`. Use `just dev` for development
or `just up` to build and serve. See [testing](docs/testing.md) for profiles and examples.

| Change | Checks from the repository root |
|---|---|
| Python | `just py-lint`, `just py-test` |
| Rust | `just rs-lint`, `just rs-test` |
| WebUI | `just web-lint`, `just web-test`, `just web-gen-check`, relevant browser tests |
| HTTP contract | `just api-lint`, `just conformance-py` and affected capability profiles |
| Indexed Markdown or manifest | `just docs-memory`, then `just docs-memory-check` |

Use the repository skills for [database migrations](.agents/skills/database-migration/SKILL.md),
[contract changes](.agents/skills/api-contract-change/SKILL.md) and
[conformance runs](.agents/skills/run-conformance/SKILL.md). OpenSpec workflows live
alongside them in `.agents/skills/`.

## Definition of done

- Spec updated (if behaviour changed) and consistent with `api/`.
- Code and tests pass locally; conformance tests pass for contract-visible changes.
- No new cross-project imports. Dependency directions still hold.
- Correct stale instructions in the same change. Update the relevant docs and local rules
  when layout, commands or conventions change.
- Keep this file under 150 lines. Put component rules in local instructions, product
  behaviour in OpenSpec and the contract, reference material in docs and workflows in skills.
  Preserve developer coverage in [docs-memory.toml](docs-memory.toml) when moving content.
