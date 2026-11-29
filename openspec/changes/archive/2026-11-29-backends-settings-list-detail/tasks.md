# Tasks

## 1. Backend list and selection routing

- [x] 1.1 Restructure the Backends tab into a list pane and a detail area: list entries show each backend's name (falling back to its id) and enabled state with pending markers and link to `#/system/backends/<id>`, and verify Vitest covers the row content and that selecting an entry updates the route (`web/src/features/system/System.test.tsx`)
- [x] 1.2 Add the list filter and independent scrolling and verify Vitest covers filtering, clearing the filter, and that the list stays operable with many entries (`web/src/features/system/System.test.tsx`)
- [x] 1.3 Wire selection to the route and the App entry point: `#/system#backends` shows the no-selection prompt, `#/system/backends/<id>` opens the tab with that backend selected, an unknown id explains the miss and keeps the list usable, and verify `web/src/app/routes.test.ts` round-trips and Vitest covers both states
- [x] 1.4 Document the list-and-detail layout and the collapsed-section disclosure in `docs/ui-guidelines.md` and verify the documented patterns match the built UI

## 2. Selected backend detail

- [x] 2.1 Move the readiness check and available-models catalog from the standalone `BackendDetail` page into the detail pane with behavior unchanged (identifier and kind shown), and verify the existing `BackendDetail.test.tsx` scenarios pass against the pane (check action, catalog refresh, stale-list retention, no request when the catalog is unsupported)
- [x] 2.2 Render the selected backend's option rows grouped under titled sections per kind from extended editor metadata, with a collapsed-by-default Advanced section that also holds unassigned fields, and verify Vitest covers the grouping order, keyboard expand/collapse of Advanced, and unknown fields rendering in Advanced
- [x] 2.3 Verify the enablement switch, pending values, override indicators, restart notice, save-conflict and read-only flows behave unchanged inside the detail pane (existing `System.test.tsx` managed-editing tests pass against the new layout)

## 3. Pin managed backend entry create and remove (conformance)

- [x] 3.1 Add conformance cases that create a backend entry (unused id plus kind) and remove a managed-only entry by nulling its options over `PATCH /v1/system/config`, and verify the authenticated conformance run passes against the Python server (`CONFORMANCE_TOKEN=test-token uv run python scripts/conformance_py.py`)
- [x] 3.2 Add conformance cases pinning that removal falls back to defaults or explicit-file supplied entries and that removing nothing is a no-op, and verify they pass in the same run

## 4. Generic add flow

- [x] 4.1 Build the Add dialog on the list: id with format and unused-id checks against running and pending entries, a kind picker with `openrouter` gated on the `openrouter-backend` capability, and per-kind fields including the write-only direct-key or environment-reference control for reflection and openrouter, and verify Vitest covers the form per kind and the openrouter gating (`web/src/features/system/System.test.tsx`)
- [x] 4.2 Stage the new entry in one revision-checked `PATCH /v1/system/config` write and handle outcomes through the existing flows (success selects the new backend with its pending settings and restart notice; validation reports beside the field; an id conflict requires a different id; read-only explains the file-based configuration path), remove `OpenRouterSetupDialog` with its tests adapted, and verify Vitest covers each outcome

## 5. Remove flow

- [x] 5.1 Add the per-row Remove menu action and its confirmation dialog naming the backend, with copy adapted to the entry's sources (managed-only versus defaults or configuration-file supplied), and verify Vitest covers both dialog variants and cancellation leaving the list and detail unchanged
- [x] 5.2 Stage removal in one revision-checked write nulling every backend option key of the entry and surface the result through pending removals and the restart notice, and verify Vitest covers the managed-only removal, the defaults or file case staging only managed settings, and conflict and read-only handling

## 6. Integration checks

- [x] 6.1 Extend the Playwright narrow-viewport keyboard flow (`web/e2e/system-config.spec.ts`) to the list-and-detail layout (keyboard selection, Advanced expand, an option edit) and verify `just web-e2e` passes
- [x] 6.2 Add web-shots fixtures for the configuration snapshot and subjects for the Backends list and a selected backend, verify `just web-shots` renders them reproducibly in all palettes and themes, and update the web-shots subject list in `AGENTS.md` section 8
- [x] 6.3 Run `just web-gen-check`, `just web-lint`, `just web-test` and the authenticated conformance run and verify all pass

## Workflow follow-up

- Archive the change after implementation and review (`/opsx-archive`), syncing the deltas into `openspec/specs/`.
