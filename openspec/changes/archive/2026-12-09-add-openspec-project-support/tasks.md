# Tasks

Each group is a separate implementation handoff. Accept group 1 with package tests, group 2 against the implemented store and HTTP server, and group 3 against the published contract.

## 1. Core and durable storage

- [x] 1.1 Define the OpenSpec opt-in in the project store protocol, an `OpenSpecSessionEvent` in the `SessionFeedEvent` union and an `OpenSpecProbe` protocol with a result value type in core. Add domain tests for the disabled default, the event's project and session fields and the probe result shape.
- [x] 1.2 Add the schema migration: `projects.openspec_enabled` with a disabled default and `project_openspec_events` on the shared session event sequence. Extend the session feed union with the OpenSpec events of the session's project and map them to `OpenSpecSessionEvent`. Extend storage tests to migrate a version 26 database, reopen it, and verify the original sessions, projects, boards and panel state plus the disabled OpenSpec default.
- [x] 1.3 Implement the opt-in flag and event recording in both stores: write the flag and one event in the same transaction on enable and disable, and record one event per observed change. Verify `ProjectNotFound` for an unknown project, survival across close and reopen, feed isolation between projects and ordering with board and command events in store tests.
- [x] 1.4 Document the new schema version and its rollback in `AGENTS.md` alongside the existing schema notes. Accept with `uv run pytest py/packages/core/tests py/packages/store/tests`.

## 2. Contract, probe, reader and server

- [x] 2.1 Define the `openspec` capability, `openspec_enabled` on `Project` and in the project merge patch, the project-scoped OpenSpec read operations with their schemas, `openspec.updated` in the session event union and the five problem codes in `api/openapi.yaml`, `api/schemas/` and `api/CONVENTIONS.md`. Add capability-gated HTTP-only conformance cases with documented project directory and CLI version fixtures before implementing handlers. Regenerate contract-derived artifacts and verify with `just api-lint` and `just web-gen-check`.
- [x] 2.2 Implement the CLI probe and its stub: fixed argv without a shell, the project directory as working directory, an environment allowlist, a timeout, an output cap, a sanitized single-line error record, a per-project cache with a short TTL and the supported range constant; inject the stub in tests and in the conformance profile. Verify supported, unsupported, missing and unparseable outcomes in unit tests.
- [x] 2.3 Implement the reader and the read routes: a path-safe walk of the project's `openspec` directory, `.openspec.yaml` parsing, artifact status for the known schema, checkbox task counting, delta capability paths, artifact text, the archive list and detail, the unknown change and file problems and the action list with availability and reasons. Verify status codes, response schemas, disabled projects, the symbolic link and store declaration cases and unauthenticated access through HTTP.
- [x] 2.4 Connect enabling to the checks and record `openspec.updated`: a project patch with `openspec_enabled: true` runs the directory, OpenSpec root and probe checks and leaves the project disabled with the documented problem on failure; enabling and disabling record an event; `tool.returned` turn events of sessions in enabled projects trigger a bounded fingerprint comparison that records one event when the data changed; `openspec` is advertised only when the store and probe are wired. Verify re-checks on a stale probe, delivery to every session of the project, absence for other projects, replay after `Last-Event-ID` and capability gating in server tests.
- [x] 2.5 Document the capability, project field, event and problem codes in `AGENTS.md` and `api/CONVENTIONS.md`. Run server package tests and `just conformance-py`; verify the new cases execute against an openspec-capable profile and skip on a profile without the capability.

## 3. Session panel tab and WebUI

- [x] 3.1 Generalize the panel's session-feed subscription to dispatch frames to per-type invalidators, add the OpenSpec tab definition with its requirements, extend the tab context with `changeName`, `changeHref`, `openspecHref` and `submitText`, and add the optional `/changes/<name>` route segment. Component- and router-test one subscription for both tabs, tab availability for projectless, directoryless, disabled and unsupported cases, encoded change names, deep links and Back across change selection.
- [x] 3.2 Build the tab's reads: project OpenSpec state, change detail, artifact text and archive queries keyed by connection and project, invalidated on `openspec.updated`, with a manual refresh. Component-test loading, empty, failure and retry states and a refresh after an event.
- [x] 3.3 Build the tab's views: the changes in flight with task progress and artifact presence, a change with its artifact pipeline, task checklist and delta specs, artifact rendering through the existing safe Markdown renderer, the archive list and an archived change, and the compatibility state with its problems. Component-test a `skip_specs` change, an unknown schema, a plain list item that is not a task, an unsupported-version state and an unavailable project.
- [x] 3.4 Add the actions: controls that submit the project's command template for a change through Chat's turn submission with the agent-turn indicator, stay disabled with the reported reason when unavailable, and offer a copyable change link. Component-test that an available action sends the expected turn text, an unavailable action sends nothing and shows its reason, and a copied link resolves back to the tab and change.
- [x] 3.5 Update `docs/ui-guidelines.md` and `web/src/strings.ts`, extend the `web-shots` fixtures with the OpenSpec tab at standard and narrow widths, and add a browser test that opens the tab, selects a change, starts an action and sees the turn in the transcript. Accept with `just web-test`, `just web-build` and `just web-e2e`.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived result.
