# Design

## Context

See proposal.md for scope. The existing Projects route selects an editor. Sessions.tsx wraps the project name and chevron in one disclosure. BoardTab owns launch state and BoardRunForm reads a required Session. OpenSpecTab receives project data, navigation URLs and a chat submission callback. Project events currently arrive via session streams.

## Goals / Non-Goals

Allow a project with zero chats to show and run work. Keep both board surfaces consistent without depending on an arbitrary last chat. Preserve the board workflow, project opt-ins and all existing session links. Retain the session-first landing and free-standing chats. No additional management dashboard, task type or sorting model.

## Decisions

### Keep editor URLs stable

Reserve `#/projects` and `#/projects/<id>` for the existing editor. Use these new addresses under the same project, encoding each dynamic segment independently.

| Suffix after the project ID | Content |
| --- | --- |
| /board | Full board |
| /board/cards/<cardId> | Reveal, scroll to and focus an inline card |
| /sessions | Complete session list |
| /openspec | Existing reader |
| /openspec/changes/<name> | Selected change |

Resolve the name link to a concrete tab using a local preference scoped to connection, active workspace and project. Save only successfully visited tab names. Check availability after loading the project, including direct visits beyond the first catalog page. A stale explicit link should explain the unavailable destination. A stale preference falls back automatically. Separate sibling links and disclosure controls preserve keyboard navigation. The project menu and page header open the same settings editor.

### Compose the project page from existing views

Keep the project header and tabs outside the scrollable area. Sessions uses listSessions with project_id on every page and the existing row actions. Derive the Agents column from session_participants in order, retaining distinct memberships, including repeated agents. Keep selection independent of the sidebar filter. Use the existing OpenSpec queries and reader with project links and optional chat submission. Omit chat actions when there is no submission target. Test wide content, long code and narrow screens before considering a new layout.

### Keep frequent actions on the board

Reuse project queries, forms and mutations across two layouts. Keep the panel's vertical presentation and session links. Render a separate compact card face on the project grid to avoid repeating full forms in every column. Keep three columns with sticky headings, minimum readable widths and horizontal overflow within the board. Use subtle surfaces, compact spacing, restrained type accents and visible focus.

```text
v Atlas   +  #  ... | Atlas                                  ...
                    | Board     Sessions     OpenSpec
                    |
                    | Backlog  2        In progress  1    Done  4
                    | +---------------+
                    | | Feature   ... |
                    | | Project tabs  |
                    | | Details...    |
                    | | c c c +2  >   |
                    | +---------------+
                    | + Add task
```

Use separate buttons for expanding text and history, with independent links for session icons. Keep complete history accessible even for one to three sessions through the menu. Preserve access to existing scenario results. Copy a project card URL from the grid and a session URL from the panel. A panel shortcut to the full board preserves any selected card. Use existing forms inline for create and column rename. Keep type selection in the card menu.

Use local Material Symbols Outlined SVGs with attribution and license, reusing one icon wrapper. Suggested mappings are play_arrow, description, pan_tool_alt, check_circle, edit, content_copy, add and more_horiz. Map task, bug, feature, improvement, ideas, review and debate to task_alt, bug_report, extension, trending_up, lightbulb, rate_review and forum. Keep labels accessible without color or hover. Limit unrelated icon edits to the Skills and system configuration pencils.

### Share one launch dialog

Extract the dialog controller from BoardTab. Pass project, card, optional initial memberships and success callback. Replace the required session and session-keyed agent query with eligible agent selection keyed by authenticated connection and workspace. Copy ordered memberships and roles on panel invocation. Start empty on project invocation, including after a previous panel launch. A synthetic session would introduce unintended history and defaults.

Use the existing dialog primitives with focus containment, a scrollable body and return focus. Preserve task-specific validation, role editing, saved input selection and scenario options. Block duplicate submission, retain launch identity on ambiguous retries of identical input and refresh stale task types before reconfirmation. On success invalidate board and session reads and navigate to the returned conversation. Never create a session merely to open the dialog.

### Bound board read cost

Use the capability and ordering in specs/http-api-contract/spec.md. Share a response schema for summary fields. Keep mutations strict and tolerate earlier responses. Batch the authorized project history and current session activity in the store read path. Group by card and session, taking the newest launch time, then rank and select three per card. Use current session activity rather than scenario completion to drive indicators. Preserve launch timestamps after rename and suppress live fields on unavailable links.

Avoid per-card HTTP history and per-session detail fan-out. Fetch full history only for expanded cards. Reuse existing history ordering, access checks and query invalidation. On legacy servers show history on demand when runs are supported. A mutation response lacking summaries triggers a fresh read.

### Refresh without a conversation

Revalidate the visible project board on entry, focus, return from a conversation and successful mutations. Start with a 15-second refresh while visible, including expanded history, pausing when hidden or unavailable. Keep session panel event invalidation. A new project stream would expand the transport contract for a view that can tolerate brief staleness.

## Risks / Trade-offs

- Periodic reads can lag activity or load large projects. Measure query counts and payload sizes, deduplicate requests and stop polling on access loss.
- A moved session can retain a historical association. Check session access before exposing title or activity and invalidate cached data on connection changes.
- Narrow layouts can obscure actions. Check touch targets, keyboard access, long titles and dialog scrolling.
- Native title hints are unavailable on many touch devices. Expanded history provides visible names and times.

## Migration Plan

Publish the additive schemas and conformance checks, enable summaries in Python with both stores, then regenerate and adopt the WebUI client. Older clients ignore new response fields. Older servers retain on-demand history. Roll back the UI independently or withdraw the summary capability. No persisted task or session data changes.
