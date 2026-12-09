# Design

## Context

The session panel now hosts project-scoped tabs. `web/src/features/panel/tabs.tsx` keeps a `PANEL_TABS` registry of `{id, label, requires(context), render(context)}`; Chat builds the tab context from the session and its project, patches `panel` on the session, applies a link's tab idempotently and keeps the board fresh through `useSessionPanelEvents`. The session route is `#/sessions/<id>/panel/<tab>/cards/<id>`. On the server, `project_board_events` joins the session feed by the session's project, each board mutation writes its event in the same transaction, and `board_enabled` is an additive project field validated in the project patch. OpenSpec itself is files plus a globally installed CLI: `openspec/changes/<name>/{proposal.md,design.md,tasks.md,specs/<capability>/spec.md,.openspec.yaml}`, `openspec/changes/archive/<name>`, and `openspec/config.yaml`; the CLI reports its version through `openspec version --json`; a project can declare a store, define its own schema, nest change directories and use symbolic links. Turns reach OpenSpec through the project's `.opencode/commands/opsx-*.md` templates and the execution tools. See proposal.md for motivation and the specs for requirements.

## Goals / Non-Goals

**Goals:**

- Reads that launch no process and stay inside the project's own directory.
- One explicit, user-initiated process launch — the version probe on enable — behind a testable seam.
- A first-party capability that follows the board's patterns: project opt-in, project-scoped reads, durable project events, one panel tab.
- Agent-side behavior untouched.

**Non-Goals:**

- An extension runtime, drop-in discovery or a generic extension message envelope.
- Deterministic local actions, their locks and any turn blocking.
- Browsing main specs, editing artifacts from the panel, and a filesystem watcher.
- Project-scoped permalinks for changes, store-declared roots, and workflow graphs for project-local schemas.
- Any agent tool, prompt or Skill for OpenSpec.

## Decisions

1. **Follow the board's shape.** Advertise `openspec`; add `openspec_enabled` to `Project` and the project merge patch, validated like `board_enabled`; expose reads under `/v1/workspaces/{workspace_id}/projects/{project_id}/openspec`; add `openspec.updated` as a project-scoped source in the session feed; register one `PanelTabDefinition`. A later extraction can replace the registration without inventing a second pattern.
2. **Keep the opt-in as one project column.** Add `projects.openspec_enabled` with a disabled default rather than a separate table, because the flag is the only durable per-project state and the probe result stays volatile. A `project_openspec` table like `project_boards` would be more machinery for one boolean.
3. **Probe through an injected component.** `OpenSpecProbe` is a small protocol. Production runs `openspec version --json` with a fixed argv and no shell, in the resolved project directory, with an environment allowlist that disables telemetry, update checks and interactivity, under a timeout and an output cap, and reports only the version and install scope. The composition root injects a stub for tests and for the process-free conformance profile. Results are cached per project with a short TTL, refreshed on enable and re-checked when stale; the supported range is a constant reported in status and problems. This is the first process launch from a request path, so it stays narrow and has no other callers.
4. **Read files and interpret only what is needed.** A server-side reader walks `<project>/openspec` with descriptor-relative opens that never follow symbolic links, parses `.openspec.yaml` with the existing YAML parser for `schema`, `created`, `goal` and `skip_specs`, derives artifact status only for the `spec-driven` graph and reports files without status for any other schema, counts tasks by the checkbox rules the specs state, and ignores unknown files and keys. Store declarations and global defaults are not followed. Reads are computed per request in the first version; a fingerprint cache is a later optimization if large archives make listing slow.
5. **Record `openspec.updated` where the server can observe change.** On enable and disable in the same transaction as the flag, and after each `tool.returned` turn event of a session whose project has OpenSpec enabled: compare a bounded fingerprint of the OpenSpec tree and record one event when it differs. Observing turn events in the server keeps core free of OpenSpec knowledge, while wrapping individual tools would miss `exec` and `shell`. External edits produce no event; the tab offers a manual refresh, and a watcher can arrive with the Files and Git tabs.
6. **Deliver the event like the board's.** Add `project_openspec_events` on the shared sequence, a branch in the session feed union joined by the session's project, an `OpenSpecSessionEvent` in the core union and one SSE frame type. The payload carries no OpenSpec data.
7. **Use one feed subscription for the panel.** Generalize `useSessionPanelEvents` into a single session-feed subscription that dispatches frames to per-type invalidators, so the board and OpenSpec tabs share one stream. The change-plan subscriber stays as it is.
8. **Extend the panel context and the session route additively.** The tab context gains `changeName`, `changeHref`, `openspecHref` and a `submitText` callback from Chat; the session route gains an optional `/changes/<name>` segment. Selecting a change pushes a route so Back walks changes, and a copied link opens the session with the tab and change selected.
9. **Actions are turns, and the server reports whether they can run.** The state read returns the action list with availability and a reason, computed from the project's discovered command templates and the server's execution setting. An available action submits a turn in the current session with the template's command line and shows the agent-turn indicator; nothing else changes in the turn. Local deterministic actions stay deferred with their locks.
10. **New problem codes, no new dependencies.** `openspec_unavailable` (404), `openspec_change_not_found` (404), `openspec_file_not_found` (404), `openspec_cli_unavailable` (409) and `openspec_version_unsupported` (409), documented in `api/CONVENTIONS.md`. PyYAML and the Markdown renderer already exist.

## Risks / Trade-offs

- The probe is the first process launch from a request path. Keep it to one fixed command with a timeout, an output cap, a sanitized single-line error record and no host paths in responses.
- A newer CLI inside the supported range could still change the layout. Unknown files and keys are ignored, statuses are derived only for the known schema, and the range is a constant a later change can narrow.
- The probe result can go stale between checks. Reads re-check on a short TTL, and a failed re-check refuses reads with the compatibility problem instead of showing possibly wrong counts.
- Listing a large archive reads every change's task file. Keep it bounded per request for now and add a fingerprint cache if it proves slow.
- A fingerprint per `tool.returned` event costs a directory walk per tool call in enabled projects. Bound its depth and entry count, and run it only for sessions of enabled projects.
- Actions depend on command templates a project may not have. The state read reports the reason and the control stays disabled instead of failing a turn.
- An action turn can stop to ask the user, as OpenSpec workflows do. The question appears in the chat transcript through the existing user-input path; the panel only starts the turn.
- The tab is unavailable for directoryless projects, by design.

## Migration Plan

Next session database migration: `projects.openspec_enabled` with a disabled default and `project_openspec_events` on the shared sequence, with the established verified prior-version backup; existing projects stay disabled. Contract: additive capability, project field, project-scoped read operations, event type and problem codes; regenerate DTOs and WebUI types and pass `just api-lint` and `just web-gen-check`. Deploy core and storage first, then the probe, reader and routes with the capability, then the WebUI tab. For downgrade, stop the service and restore the pre-migration database with its matching binary, accounting for later session, project and board writes. Update `AGENTS.md` (schema notes, capability, project field, event) and `api/CONVENTIONS.md` (problem codes and an OpenSpec section).

## Open Questions

- The probe cache TTL, and whether a manual "check again" control is needed beyond the tab's refresh.
- Whether a later version caches change reads by fingerprint, and whether the archive listing should paginate.
