# Design

## Context

See proposal.md - Why. Current state that shapes the approach:

- `web/src/features/system/System.tsx` renders the System page tabs (`system`, `server`, `workspace`, `backends`, `memory`, plus dynamic sections) and syncs the active tab to `#/system#<section>`. The `backends` tab delegates to `ConfigurationSection.tsx`, which groups `SystemConfigOption` rows by `backend_id` into one section per backend and edits each option through `ConfigEditor` and `PATCH /system/config` with the strong revision in `If-Match`. Its `EDITORS` map already carries per-field editor metadata (`backends.<field>`, secrets, boolean switch) resolved from the server-returned options; the UI never branches on kind for display.
- `BackendDetail.tsx` (route `#/system/backends/<id>` in `web/src/app/routes.ts`) is a separate read-only page: readiness check (`checkBackend.ts`) and the model catalog (`useBackendModelCatalog.ts`). `BackendRow.tsx` renders the System overview's compact rows. The only add flow is `OpenRouterSetupDialog`; there is no remove action.
- API facts (unchanged by this change): `GET /system/config` returns flat options per backend with winning source and `pending_value`, plus runtime component metadata carrying startup disablement reasons. `PATCH /system/config` merges `backends` entries by id; null removes a managed option, and `apply_managed_patch` in `py/packages/server/src/aodev_server/managed_config.py` drops the managed entry when only its `id` remains. `_defaults()` always supplies `stub`, `ollama-local`, `llamacpp-local` and `apple-fm`, so those entries exist from code defaults; explicit config files layer above the managed file. `config_validation.py` requires a new id to name a kind and requires a nonblank `api_key` or `api_key_env` for enabled reflection/openrouter entries.

## Goals / Non-Goals

**Goals:**

- One place per backend: the list selects it, the detail holds its settings, readiness check and model catalog.
- Keep every managed-editing flow intact: strong revision, pending values, override indicators, restart notice, read-only handling, validation and conflict behavior.
- Keep the API and generated types untouched; pin the entry create/remove PATCH semantics this UI relies on in spec and conformance.

**Non-Goals:**

- Any change to what backend settings mean, how they are stored, or the PATCH contract shape.
- Connection-status-check and model-catalog behavior beyond relocating where they render.
- The System overview's compact backend rows, the tab strip, and other System sections.
- Server-side search or pagination for the list; the snapshot already returns all backends.

## Decisions

1. **Master-detail inside the Backends tab (user decision).** The tab splits into a list pane on the left and the selected backend's detail in the remaining space; the sidebar and top navigation are untouched. At narrow widths the list stacks above the detail so the existing narrow-viewport keyboard flows keep working. Alternatives (a sidebar level, a standalone top-level page) were rejected in favor of staying within the System Backends tab.

2. **Selection is route-derived.** `#/system#backends` shows the tab without a selection (the remaining space prompts for one); `#/system/backends/<id>` selects that backend. The `backend` route renders the System page with the Backends tab active and the list-detail instead of the standalone detail page, so existing deep links keep working and gain the settings. List entries are plain links (`routeHref`), matching session and `BackendRow` navigation; browser Back walks selections. An unknown id keeps the list usable and explains the backend was not found.

3. **The detail reuses, not rewrites, existing pieces.** `BackendDetail.tsx`'s readiness check and catalog become part of the detail pane with their behavior and tests preserved; `ConfigurationSection.tsx` keeps its option rows, `ConfigEditor`, `save()` and error handling for the pane's fields. The System overview rows (`BackendRow`) stay as they are. Dropping the standalone page's own breadcrumbs leaves one page chrome (System header and tabs).

4. **Field grouping is WebUI metadata.** Extend the `EDITORS` map with a section and order per field (same "maintained in the WebUI" precedent as tab descriptions), for example Identity (`name`, `enabled`), Connection (`base_url`, `api_key_env`, `api_key`), Model (`model`, `model_path`, `chat_format`), and Advanced collapsed by default (`n_ctx`, `n_gpu_layers`, `n_batch`, `n_threads`, `seed`, `max_sessions`, `connect_timeout`, `read_timeout`, `supports_tools`, `verbose`, `keep_alive`, `think`, `options`). Fields the map does not know fall into Advanced (spec scenario). The Advanced disclosure is keyboard-operable per `docs/ui-guidelines.md`. The pane renders the server-returned options for the selected `backend_id` exactly as today, so no per-kind rendering logic appears.

5. **Generic add replaces the OpenRouter dialog.** An Add action on the list opens a dialog (overlays patterns): id (validated against `^[A-Za-z0-9_-]{1,128}$` and checked unused against running and pending entries), a kind picker offering the schema kinds with `openrouter` gated on the `openrouter-backend` capability, then that kind's fields from the same editor metadata. Reflection and openrouter collect a write-only direct key or environment reference, reusing the current dialog's credential control and masking. Submit stages one `PATCH` `backends: [{id, kind, ...}]` write with the current revision; success refreshes the snapshot and selects the new backend (pending state and restart notice come from the existing flows). `OpenRouterSetupDialog` is removed and its copy adapted.

6. **Remove is a confirmed managed removal, explained per source.** Each list row offers Remove in an overflow menu with a confirmation naming the backend. The confirmation adapts to the entry's sources in the snapshot: when every option is `default`-sourced or comes from explicit files/environment/CLI with no managed value or pending value, the entry has no managed contribution, so the dialog explains the backend cannot be removed here and that the enabled switch is the way to disable it, staging nothing destructive; otherwise the dialog explains that removal stages the managed settings for removal, takes effect after restart, and that a higher-priority source may still supply the backend. Confirming sends one revision-checked PATCH nulling every backend option key the request schema defines for the entry (null removes managed options; the managed entry drops when only its id remains). The existing pending, override and restart flows then show the staged removals; the entry stays listed until restart.

7. **Entry create/remove semantics are pinned, not invented.** The `system-configuration` delta states the behavior `apply_managed_patch` already implements, and conformance tests exercise create and remove over `PATCH /v1/system/config` (gated by `system-configuration-write`) before the UI ships the actions.

## Risks / Trade-offs

- [Remove depends on whole-entry PATCH semantics that were previously unspecified] → pinned by the `system-configuration` delta and conformance tests; the UI still tolerates a no-op response (empty changes list) by reporting that nothing was staged.
- [Built-in default backends can never be removed] → the confirmation says so up front and points to the enabled switch; the list keeps showing them because they are configured backends.
- [Source-based remove messaging is heuristic over the snapshot] → it only shapes the dialog copy; the PATCH itself is safe in every case, and the response drives the final outcome display.
- [The list has no server-side search] → acceptable at today's sizes (the snapshot returns everything anyway); the client-side filter and scrolling cover growth, and pagination can be added later without contract changes.
- [Grouping is maintained in the WebUI and can drift from server fields] → unknown fields land in Advanced with their existing rows, so nothing becomes uneditable.

## Migration Plan

UI-only rollout with no data migration. Old `#/system/backends/<id>` links keep working and open the richer view. The conformance additions are additive; rollback is reverting the `web/` build (and, if needed, dropping the added conformance cases).

## Open Questions

None that affect the specs or the task breakdown; placement (System Backends tab), merging the details view, and generic add were resolved with the user. Recorded assumptions: the list filter is always available (not gated on list length), an unselected tab prompts for a selection rather than auto-selecting the first backend, and list entries behave as ordinary navigation links.
