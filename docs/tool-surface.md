# Built-in agent tool surface

This guide records the conventions for the built-in tools that an agent can call, with a focus on
the read-only system inspection suite and the memory tools. Follow it when adding, renaming or
changing built-in tools so the surface stays predictable and mistakes stay easy to recover from.

## Vocabulary

The built-in tools share one argument vocabulary. Use the same name for the same concept in every
family.

| Argument | Meaning | Tools |
|---|---|---|
| `kind` | Record or area family, canonical singular identifier | `system_describe`, `system_list`, `system_get` |
| `id` | Target record identifier, or `current` for singleton kinds | `system_get` |
| `query` | Plain-text search input | `memory_search` |
| `text` | Supplied text to store or update | `memory_add`, `memory_update` |
| filters | Kind-specific narrowing such as `backend_id`, `section`, `scope`, `mode`, `audience` | list, get, or memory tools |
| `include` | Array of extension values requested for the operation | `system_list`, `system_get` |
| `limit` | Page size from 1 to 50, default 20 | `system_list`, `memory_list` |
| `cursor` | Opaque continuation from the previous result | paged tools |

Order the JSON Schema properties as required discriminators, then filters, then pagination:

```
kind -> id -> query -> text -> filters -> include -> limit -> cursor
```

`entry_id` in the memory entry tools is a documented exception: `memory_read`, `memory_update` and
`memory_delete` address an entry by `entry_id` because HTTP memory resources use the same field.

## Kind catalog

`aodev_server.system_parts` is the single part catalog. Each `Part` declares a canonical id,
aliases, a summary, and the operations (`describe`, `list`, `get`) it supports. Kind enums, dispatch,
`system_describe` topics, error text and the devtools coverage check read this catalog; do not add a
second hardcoded kind list.

- Kind ids are lowercase singular identifiers: `agent`, `backend`, `config`, `model`, `role`.
- Plural and legacy spellings are aliases that resolve to the canonical id, for example `agents` to
  `agent`, `configuration` and `settings` to `config`, and `memory_stats` to `memory-stats`.
- Results echo the canonical id, and cursors bind to it, so one spelling continues the other.
- A kind declares each operation it supports. `system_describe` catalogs every kind, including
  describe-only areas such as `server`, `credentials` and `transcripts`.
- `system_get` addresses singletons with `id="current"`, for example `defaults`, `memory-stats` and
  `session`.
- Specialized views fold into kinds where they inspect one record family: configuration values are
  `system_list` with kind `config` and an optional `section`; model catalogs are `system_list` with
  kind `model` and the required `backend_id`; memory counts are `system_get` with kind `memory-stats`.
- `system_self` stays a named view because it reports the compound current-turn context and tool
  availability.

## Tool name grammar

| Form | Purpose | Examples |
|---|---|---|
| `<family>_<verb>` | Regular family operations | `memory_list`, `system_get` |
| `<family>_<resource>` | Specialized single view | `system_self` |
| `<verb>_<object>` | Standalone action | `ask_user`, `delegate_task` |
| Shell vocabulary | Workspace sandbox tools | `ls`, `cd`, `grep`, `read`, `edit` |

The shell vocabulary is the documented exception for workspace tools. Record any new exception in
this guide.

## `include` array

Extension flags are values in `include`, declared per kind and operation in the catalog.

- `system_list` accepts `include: ["archived"]` for kind `role`.
- `system_get` accepts `include: ["text"]` for kinds `agent` and `skill`.
- Values not allowed for the kind and operation fail with an error that names where the value
  applies.
- Duplicate values and non-string arrays fail with the allowed values.
- Array order never changes results or cursor binding; the values are normalized before binding.

## Pagination

List operations default `limit` to 20, accept 1 to 50, and return an opaque cursor bound to the
caller scope, Agent, tool, canonical kind, filters and normalized include values. Continuing with a
different kind, filter, include set or spelling fails rather than mixing pages.

## Error behavior

Error text is generated from the catalog so an agent can recover without guessing.

```
unknown kind "agnt". system_list accepts: agent, backend, ... Did you mean "agent"?

"defaults" is not listable. Use system_get(kind="defaults", id="current").
system_list accepts: agent, backend, capability, config, ...

system_list kind "model" requires backend_id.
backend_id applies only to kind "model".
include "text" applies only to system_get for kinds agent, skill.
include must not contain duplicates. Allowed values: archived.
invalid cursor. Call again without a cursor to restart.
```

A known kind sent to an operation it does not support names the operation that does support it.
Unknown kinds list the values the called tool accepts and offer the nearest suggestion.

## Results

Results stay in the existing untrusted `<system-information>` envelope or memory presentation
format, echo the canonical `kind`, use `items` for lists and `item` for single records, and carry a
`next_cursor` only when more pages exist. Field output remains allowlisted, bounded to the encoded
byte limit and redacted for secrets and unsafe URLs.

## History and renames

When a built-in tool is renamed or merged, keep the retired name in the system-information family in
`aodev_core.loop` so stored results from earlier turns still receive prompt placeholder treatment
and remain replayable. Do not rewrite stored transcripts. The WebUI falls back to the raw tool name
when a call has no server label, so legacy calls remain visible.

## Adding or changing a built-in tool

1. Add or edit the `Part` entry in `aodev_server.system_parts`: id, aliases, summary, operations,
   filters and include values. Keep ids canonical singular and aliases unique.
2. Let the tool schemas and dispatch read the catalog; do not write a separate enum.
3. If you add a kind, add its description entry in `devtools/system_catalog.py` (or an entity schema
   for a resource) and regenerate `system_description.json` with
   `uv run aodev-devtools api gen-system-info`.
4. Add error and behavior tests covering the new operation, invalid and inapplicable arguments,
   alias cursor continuity and the tool enum projection.
5. Update built-in guides and this guide. The guide reference check validates cited tool names,
   kinds and settings against the live catalog.
6. Update the devtools policy entries for added or removed tools and run `just api-lint`,
   `just py-lint`, `just py-test`, the WebUI checks when labels change and `just docs-memory` with
   `just docs-memory-check`.

## Project board assignments

Current project task assignments in model requests include the original card
and worker IDs, the current card state, the initiator and the executing roster.
The admission brief and its result snapshot stay fixed. Later turns carry the
live assignment without repeating its result history. Call
`project_board_inspect` for current card details or page an admitted worker's
result snapshot using its worker ID.

Continue assigned work with the original IDs. `project_board_take` reports
`reused: true` for a sole matching ordinary assignment and reports candidate
workers when several match. Use `assigned_to_you` and `can_finish` to identify
eligible work. Clarify an ambiguous target before calling
`project_board_finish` with the exact IDs and a nonblank summary. Ordinary
replies leave work active, and scenarios complete through their own workflow.

## Project board artifacts

Use `project_board_add` with optional `artifacts` to commit input references
with a new card and its relations. Use `project_board_attach` with `card_id`
and one `artifact` for an existing card. A duplicate input retains the first
link and reason.

```json
{"kind":"openspec","reference":{"change":"release-plan","archived":false,"artifact":"tasks","section":"2"},"reason":"Verify the release checklist."}
```

Use the exact change name in Current, or the full archived name with
`archived: true`. Omit `artifact` for a whole change. Select `proposal`,
`design`, `specs` or `tasks`. An exact `capability` selects a delta under
`specs`, and an exact `section` selects a heading in `tasks`. Supply a
nonblank reason when it helps the reader understand the link.

Publish optional `artifacts` on `project_board_finish` with the exact
`card_id`, `worker_id` and nonblank `summary`. The output references belong
to that worker's new result and their membership is immutable. A retry
retains the original arguments. Invalid targets reject an entire fresh batch.

Use `project_board_inspect` with `card_id` and optional `result_id` to find
live `input_artifacts` and `output_artifacts`. Follow references reported as
available. Report an unavailable or ambiguous target with its stored
selectors. Admission keeps the references in the worker snapshot, including
the outputs of prior results. Use `worker_id` and `cursor` to page that
snapshot. References carry selectors and provenance. OpenSpec document bodies
stay in OpenSpec.

Use `project_board_detach` with `card_id`, the exact input `artifact_id` and
a nonblank removal reason. The interactive user must answer the exact
preview once. The review may remove an unavailable input. Chat messages and
reusable approvals do not authorize removal.
