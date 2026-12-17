# Proposal

## Why

The built-in introspection tools have grown by accretion: `system_list` and `system_get`
already disagree about which entity kinds exist, shared arguments have different names and
orders across tools, and near-duplicate names (`system_list` vs `system_list_models`) invite
argument drift. In a recorded turn an agent asked about memory tools called
`system_list(kind="defaults")` and received only `unknown entity kind` - a valid kind for
`system_get`, an empty answer for recovery.

## What Changes

- Introduce one part catalog that is the single source of truth for entity kinds and the
  operations each supports. Generate kind enums, dispatch, `system_describe` topics, error
  text, guide tables and the CI coverage check from it.
- Use one argument vocabulary and a fixed argument order across the built-in tools:
  `kind`, `id`, `query`, `text`, filters, `include`, `limit`, `cursor`.
- **BREAKING** (agent-facing tool names): fold `system_list_models`, `system_get_config` and
  `system_memory_stats` into `system_list`/`system_get` through `kind`. The suite becomes
  `system_describe`, `system_list`, `system_get`, `system_self`.
- Canonicalize kind names in the singular with plural aliases (`agents` -> `agent`), shared by
  `system_describe`, `system_list` and `system_get`.
- Replace `include_archived`/`include_text` with an `include` array validated per kind, and
  align the list page default to 20 entries (maximum 50).
- Make errors actionable: name the valid values and redirect a known kind to the operation
  that supports it.
- Keep legacy tool names recognizable in stored history so old transcripts are still treated
  as system-information results.
- Document the conventions in a developer-facing style guide so future tool additions follow
  the same rules.

## Capabilities

### New Capabilities

- `agent-tool-surface`: conventions for naming built-in agent tools, the shared argument
  vocabulary and order, the part catalog, and the error behavior that keeps the surface
  predictable as tools are added.

### Modified Capabilities

- `agent-system-information`: the suite's tool set, kind model and catalog completeness
  requirements change; the safety, scope and content requirements stay as they are.

## Impact

- `py/packages/server`: system tool specs and handlers, system description mapping.
- `py/packages/core`: system tool names in the loop and the historical-result recognition.
- `devtools`: system catalog generation and coverage checks.
- Built-in guides under `py/packages/server/src/aodev_server/built_in_skills`, developer docs
  and `docs-memory`.
- Tests in server, core, devtools and the web tool-call labels.
- No HTTP API change and no memory permission change: `memory_tools` values stay
  `memory_read`, `memory_add`, `memory_update`, `memory_delete`.
