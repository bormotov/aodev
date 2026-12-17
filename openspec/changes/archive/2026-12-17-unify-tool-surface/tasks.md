# Tasks

## 1. Registry foundation

- [x] 1.1 Add the `Part` registry module in `aodev_server` with canonical singular ids, plural and legacy aliases, summaries, supported operations, per-kind filters and include values; verify with unit tests for unique ids and aliases, alias resolution and every operation kind being describable
- [x] 1.2 Add kind normalization (alias to canonical) used before validation and cursor binding; verify `agents` and `agent` share one cursor stream in a unit test

## 2. Tool projection

- [x] 2.1 Generate `system_describe`, `system_list` and `system_get` specs and dispatch from the registry, keeping per-tool kind enums; verify each tool enum equals the registry projection in a server test
- [x] 2.2 Fold `system_list_models`, `system_get_config`, `system_memory_stats`, `defaults` and `session` into kinds (`model` with `backend_id`, `config` with `section`, `memory-stats` and singletons with `id=current`); verify existing server tests for model catalog states, configuration provenance, contextual memory counts and the current session still pass through the new calls
- [x] 2.3 Replace `include_archived` and `include_text` with the validated `include` array and align the list default to `limit=20` for system and memory tools; verify archived role lists, paged agent prompt and Skill body, invalid value, inapplicable value and duplicate value cases
- [x] 2.4 Keep `system_self` as the turn view and make its tool availability read the registry; verify its output for callable, disabled, restricted and unavailable tools in a server test

## 3. Error behavior

- [x] 3.1 Add registry-generated error text for unknown kinds (with nearest suggestion), known kinds sent to the wrong operation, filters that do not apply to a kind, and invalid cursors; verify each template with a server test, including the recorded `system_list(kind="defaults")` case

## 4. Catalog generation and coverage

- [x] 4.1 Update the devtools catalog mapping for the folded kinds and regenerate `system_description.json`; verify the generated file is stable and committed
- [x] 4.2 Extend the devtools coverage check to compare registry kinds and operations with OpenAPI entities, configuration sections and registered tool enums; verify a deliberately drifted kind fails the check with the kind and tool named

## 5. History and labels

- [x] 5.1 Map retired tool names (`system_list_models`, `system_get_config`, `system_memory_stats`) to the system-information family in `aodev_core/loop.py`; verify a resumed session with a stored legacy result still gets the placeholder treatment
- [x] 5.2 Verify the web tool-call label falls back to the raw name for an unknown or legacy tool name instead of hiding the call

## 6. Guides and documentation

- [x] 6.1 Update the built-in guides (`using-memory`, `configuring-memory`, `understanding-aodev`, `configuring-agents-and-skills`, `working-with-projects-and-workspaces`, `configuring-integrations-and-capabilities`) to the new tool names and kinds; verify the guide reference check passes
- [x] 6.2 Write `docs/tool-surface.md` with the vocabulary, grammar, catalog rules, include rules, error templates and the adding-a-tool checklist, and index it for `docs-memory`; verify `just docs-memory-check` passes
- [x] 6.3 Update developer docs that name the system tools (`docs/memory.md`, `docs/server-resources.md`, `docs/agent-roles.md` if affected) and verify no stale tool name remains in an indexed document

## 7. Integration verification

- [x] 7.1 Run `just py-lint` and `just py-test` from the repository root and fix every failure in the touched Python projects
- [x] 7.2 Run `just web-lint`, `just web-test` and `just web-gen-check` and fix every failure
- [x] 7.3 Run `just docs-memory-check` and review the beginner scenario expectations that cite tool names

## Workflow follow-up

- Archive the change after review, then verify the archived specs build the expected capability pages.
