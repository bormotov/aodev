# Design

## Context

See proposal.md for scope. Sessions.tsx already groups loaded session trees using paginated workspace projects. The project editor has a direct route. The working board shortcut depends on a conversation panel. The v1 updateSession contract and test_projects.py currently reject project_id even when projects are supported. Both stores already persist nullable membership.

## Goals / Non-Goals

Keep one source of truth for membership across navigation, storage and subsequent turns. Keep startup, existing session links, task ownership and the project editor intact. No new route, background session creation or stream event is required.

## Decisions

### Use independent controls in each row

Keep a labelled heading inside the row. Put the disclosure, project name, plus, board icon and overflow in separate positions. A whole-row toggle would occupy the future name link and interfere with adjacent actions. Reuse the header graphic in a native disabled button without an href or click handler. Read board_enabled from project metadata, without fetching boards. Project settings opens the existing editor by ID.

Track collapsed IDs per connection and workspace for the lifetime of the shell, with a distinct No project key. Start expanded to preserve current navigation. Derive temporary search expansion separately from disclosure and Older sessions state. A branch whose parent belongs elsewhere renders as a root under the existing grouping rules.

### Extend the current merge patch

Use session-project-move because projects alone already ships with immutable membership. A separate move endpoint would duplicate update authorization and complicate atomic title and panel edits. Send only the selected field from Move to.

| PATCH body | Effect |
| --- | --- |
| `{"project_id":"project-42"}` | Assign or change project |
| `{"project_id":null}` | Remove membership |
| `{"title":"Notes"}` | Keep membership |

Distinguish omission from explicit null through field presence across the server and core boundary. Validate strict input and source access, resolve the destination in the active workspace and serialize the update with turn admission and project deletion. Apply all fields in one store operation. Reuse the busy guard for running work, including suspended turns and live scenarios. A repeated membership alone is a no-op. Preserve ordinary patch semantics for other fields. Apply the same checks in memory and in a SQLite transaction.

### Move only the selected session

Moving a full subtree would silently move independent conversations. Preserve parent IDs, inherited transcript boundaries and assignment records. Re-resolve project-local Skills, directory, board and OpenSpec eligibility on the next turn. Never rewrite a launch's project, move its results or infer access from its session link. Continue enforcing project access on historical operations and session access on linked conversations.

### Reconcile from the server response

Reuse the project catalog independent of search, expansion or session pagination. Allow nested keyboard navigation, Escape back to Move to, touch selection and scrolling. Handle loading and retry without treating a partial catalog as complete. Suppress duplicate submissions. A rejected move leaves the conversation and its draft intact. Refetch after ambiguous failures.

Update the session detail and loaded lists from the returned session, invalidate old and new membership queries and refresh header context. Rebind project-dependent panels and event subscriptions on membership change even when the session ID stays constant. Drop stale project data and ignore late responses. Preserve unrelated tabs and existing fallback rules for unavailable tabs. Restore focus to the moved row or a surviving sidebar control.

## Risks / Trade-offs

- Narrow rows → truncate long names visually, preserve accessible names and test keyboard, touch and minimum sidebar width.
- Stale permissions or deleted destinations → validate at write time, refresh choices on failure and keep rejected patches atomic.
- Existing open streams → check current membership for project events, exercise live changes and replay with old and new projects. Other clients reconcile on their next read.
- Old links to a session-scoped board → resolve only cards accessible in the current project. Never follow a stale card reference into another workspace.

## Migration Plan

Ship the contract and HTTP checks first, then enable the Python capability with both stores. Regenerate the client before consuming it. Older clients can continue omitting project_id. Rolling back the UI or withdrawing the capability leaves persisted membership readable by existing versions. No data backfill is needed.
