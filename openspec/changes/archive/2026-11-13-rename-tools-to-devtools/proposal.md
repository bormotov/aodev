# Proposal

## Why

The word "tool" currently means two unrelated things in this repository. An **agent tool** is a
function the model can call (`ToolCall`, `ToolSpec`, `ToolRegistry`, `StubTool`, the
`aodev_core.tools` package, and the coming tool listing in the CLI and API). **Development tooling**
is the Python workspace member in `tools/` (distribution `aodev-tools`, import package `aodev_tools`,
command `aodev-tools`) that runs `api lint` and `api gen-models`.

`aodev_core.tools` and `aodev_tools` sit side by side, AGENTS.md tells agents to "put tooling in
`tools/`", and a future `aodev tools list` would be one character away from `aodev-tools api lint`.
The collision costs little to fix now and much more once real agent tools exist. "Tool" keeps its one
domain meaning; development tooling becomes **devtools**.

## What Changes

- **Rename the workspace member and its identifiers** (internal, **BREAKING** for this repository
  only; no external clients and no compatibility alias):

  | Before                       | After                |
  |------------------------------|----------------------|
  | directory `tools/`           | `devtools/`          |
  | distribution `aodev-tools`   | `aodev-devtools`     |
  | import package `aodev_tools` | `aodev_devtools`     |
  | console script `aodev-tools` | `aodev-devtools`     |

  The move is a single `git mv` commit so file history is preserved. Command behaviour, options and
  output do not change; only names do.
- **Update every reference to the old names** in the tracked tree: root `pyproject.toml` (workspace
  `members`, root `dependencies`, `[tool.uv.sources]`, `testpaths`), `uv.lock` (regenerated), the
  `justfile` recipes that call the command, `rs/xtask/src/main.rs`, `AGENTS.md`, and the generated DTO
  header that tells developers which command regenerates the models.
- **Update `AGENTS.md`** with a Terminology rule ("tool" always means an agent tool; development
  tooling is "devtools"; Rust-specific tooling stays in `rs/xtask`), the layout tree, the "where
  tooling goes" table and sentence, and the Python dependency-direction sentence.
- **Add a guard test** in `devtools/` that fails when a tracked file outside an explicit allowlist
  reintroduces `aodev-tools`, `aodev_tools`, or a repository-root `tools/` reference. The directory
  pattern is anchored so agent-tool paths such as `aodev_core/tools/` never match.
- **Verify the rename end to end**: a clean-checkout `uv lock` + `uv sync --frozen` drops the stale
  `aodev_tools` package, all project gates pass, and `uv run aodev-devtools --help` works while
  `uv run aodev --help` still lists only product commands.

### Inventory recorded during planning

Searched all tracked files (`git grep`, including hidden files; archived changes excluded and
classified as historical):

| Hit | Classification | Action |
|-----|----------------|--------|
| `pyproject.toml` (lines 11, 25, 28, 31) | dev tooling | update member, dependency, source, `testpaths` |
| `justfile` (line 33, `api-lint`; any `gen-models` caller) | dev tooling | update package and command |
| `tools/pyproject.toml`, `tools/src/aodev_tools/**`, `tools/tests/**` | dev tooling | move with `git mv`, rename package |
| `uv.lock` (lines 20, 152, 179, 196) | dev tooling | regenerate with `uv lock` |
| `py/packages/server/src/aodev_server/api/models/__init__.py` (module docstring) | dev tooling | update the documented command names |
| `AGENTS.md` (lines 5, 80, 125, 133, 230-235 and the commands list) | dev tooling | update layout, wording, commands |
| `rs/xtask/src/main.rs` (line 2 doc comment) | dev tooling | update path |
| `openspec/changes/archive/**` (6 files) | historical | leave unchanged |
| `aodev_core/tools.py`, `ToolCall`, `ToolSpec`, `ToolRegistry`, `StubTool`, API `tools` field | agent tool | leave unchanged |
| No hits in `api/`, `docs/`, `web/`, `README.md`, `.github/`, editor configs | none | nothing to do |

Observed during planning: `scripts/bootstrap.sh` is referenced by `AGENTS.md` but is **not tracked**
in this repository (only `scripts/conformance_py.py` exists), and there is no CI configuration, no
committed editor run configuration, and no `api/CONVENTIONS.md` mention of the dev tooling. The
bootstrap and CI steps below are therefore conditional.

## Capabilities

### New Capabilities

- `repo-layout`: durable repository conventions for naming and placing development tooling, the
  distinction between agent tools and devtools, and the guard that prevents the old names from
  returning.

### Modified Capabilities

None. No product behaviour, API surface or runtime contract changes.

## Impact

- Affected files: `pyproject.toml`, `uv.lock`, `justfile`, `AGENTS.md`, `tools/` → `devtools/`,
  `rs/xtask/src/main.rs`, and the generated DTO module docstring.
- New: `devtools/tests/test_no_legacy_tooling_names.py` and the `repo-layout` capability spec.
- No dependency added; the moved member keeps its existing dependencies.
- Contributor action after pulling: run `uv sync` so the environment replaces `aodev-tools` with
  `aodev-devtools`. Shell aliases and IDE run configurations outside the repository are not covered
  and are listed for maintainers to update.
- Open branches with work under `tools/` will conflict; Git rename detection normally resolves them,
  but the rename should land before new work starts in the member.
