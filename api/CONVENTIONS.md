# API Conventions

These conventions apply to the language-neutral HTTP API contract defined in
`api/openapi.yaml` and shared by every implementation (Python MVP, Rust
cluster, WebUI, and any third-party client). All implementations MUST follow
them; all clients MAY rely on them.

## Base Path

The default API base path is `/v1`. Versioned Memory, Agent and Role create
and patch operations, command-aware turn submission and negotiated board workflow
writes use `/v2`. The contract is node-agnostic
across paths and request and response fields.

## Content Types

Request and response bodies use UTF-8 JSON. The turn and session event
streams use `text/event-stream` (server-sent events).

## Identifiers

All resource identifiers (session id, turn id, backend id, cursor, etc.) are
opaque strings matching `^[A-Za-z0-9_-]{1,128}$`. Clients MUST NOT parse
identifier structure or rely on any particular format.

## Timestamps

All timestamps are RFC 3339 in UTC, with a trailing `Z` (for example,
`2026-11-11T15:30:00Z`).

## Pagination

List endpoints support two query parameters:

- `limit` — an integer from 1 to 200, default 50.
- `cursor` — an opaque token returned by a previous page.

Responses have the shape `{ items, next_cursor }` where `next_cursor` is `null`
on the last page.

Servers advertising `catalog-name-sort` accept optional `sort=name` on every
supported operation among `listSkills`, `listDiskSkills`, `listSkillCatalog`,
`listAgents`, `listRoles`, `listRoleAgents` and `listProjects`. Omission
preserves each operation's existing default order and cursor behavior.

Name order applies to the eligible entries after filtering and before pagination.
Compare Unicode case-folded names left to right by code point. When both positions
begin ASCII digits, compare maximal digit runs by numeric value (ignoring leading
zeros), then consume equal runs together. Break equal-name ties by ascending
opaque ID. The last page returns a null cursor.

Reuse cursors only with unchanged sort, filters and scope. With unchanged data,
continuation yields every eligible entry exactly once. A missing cursor anchor in
a name-ordered query or an unsupported sort value returns HTTP 400 with
`validation_error`. Restart pagination after changes to names or eligibility;
concurrent updates have no snapshot guarantee.

## Evolution

Changes inside `v1` are additive only:

- New response fields, event types and content part types MAY be added.
- Clients MUST ignore unknown response fields, unknown event types and unknown
  content part types.
- Request bodies are strict (`additionalProperties: false`); unknown request
  fields are rejected rather than silently ignored.
- A breaking change requires a new API version (for example `/v2`).
- Versioned Memory, Memory permissions and board workflow writes retire their
  superseded v1 writes on servers advertising the corresponding capability.

## Errors

Errors use `application/problem+json` (RFC 9457) with an extra machine-readable
`code` field:

| code | HTTP status | Meaning |
|------|-------------|---------|
| `validation_error` | 400 | Invalid request body or parameters |
| `unauthorized` | 401 | Missing or invalid bearer token |
| `session_not_found` | 404 | Session does not exist |
| `turn_not_found` | 404 | Turn does not exist |
| `backend_not_found` | 404 | Backend does not exist |
| `agent_not_found` | 404 | Agent does not exist |
| `agent_name_conflict` | 409 | Another active agent uses the requested name |
| `memory_permissions_version_retired` | 410 | The v1 Agent or Role write was retired. Problem detail gives the replacement route. |
| `agent_archived` | 409 | An archived agent cannot be updated or selected for a new session |
| `session_busy` | 409 | A running or suspended turn or a compaction blocks admission |
| `session_conflict` | 409 | Concurrent write conflict on the session |
| `command_not_found` | 404 | The command is unknown or unavailable in the caller's session context |
| `user_input_not_found` | 404 | Structured input request does not exist in the session or is not visible to the caller |
| `user_input_not_pending` | 409 | Structured input request was already answered, dismissed or cancelled |
| `change_plan_not_found` | 404 | Change plan is unknown or unavailable to the reviewer |
| `change_plan_not_pending` | 409 | A plan decision is incompatible with its current state |
| `project_board_unavailable` | 404 | The selected project's board is disabled |
| `project_board_column_not_found` | 404 | The column is absent from the selected board |
| `project_board_card_not_found` | 404 | The card is absent from the selected board |
| `project_board_result_not_found` | 404 | The result is missing, incomplete, inaccessible or owned by another project |
| `project_board_creation_conflict` | 409 | The creation identifier was used with different input |
| `project_board_run_conflict` | 409 | A launch identifier was reused with different input |
| `task_chat_project_mismatch` | 409 | The conversation is outside the card's project |
| `task_chat_request_conflict` | 409 | The same Take into chat key was used for another card or recipient selection |
| `project_board_review_comment_not_found` | 404 | The Review thread is missing or inaccessible |
| `project_board_review_comment_conflict` | 409 | The thread cannot accept this closure in its current state |
| `project_board_debate_not_found` | 404 | The Debate run or board is unavailable in this scope |
| `project_board_debate_conflict` | 409 | The round is stale, another continuation won or the run ended |
| `project_board_debate_invalid` | 422 | The continuation contains malformed or inapplicable edits |
| `project_board_debate_human_required` | 403 | The caller cannot continue a Debate as a human |
| `project_board_task_type_conflict` | 409 | The card task type changed after launch review |
| `project_board_move_conflict` | 409 | The action is unavailable in the card's current column |
| `board_worker_conflict` | 409 | The target worker is unavailable, already consumed or scenario-controlled |
| `board_work_request_conflict` | 409 | A Take or Finish request ID was reused with different input |
| `board_workflow_version_retired` | 410 | The board workflow write requires v2 and the Problem detail gives the replacement path |
| `openspec_unavailable` | 404 | The selected project has not enabled OpenSpec support |
| `openspec_change_not_found` | 404 | The requested OpenSpec change does not exist |
| `openspec_file_not_found` | 404 | The requested artifact or delta spec file does not exist |
| `openspec_section_not_found` | 404 | The Tasks document has no heading for the requested section key |
| `openspec_reference_ambiguous` | 409 | Multiple archives or Tasks headings match the reference |
| `openspec_cli_unavailable` | 409 | The OpenSpec CLI cannot be launched or its version read |
| `openspec_version_unsupported` | 409 | The reported OpenSpec CLI version is outside the supported range |
| `events_expired` | 410 | Requested event stream events are no longer retained |
| `invalid_host` | 400 | `Host` header not accepted on this bind |
| `internal_error` | 500 | Unexpected server failure |

Failures of a turn that is already running are not HTTP errors; they are part
of the turn (carried by `turn.failed`).

## Security

The contract declares an HTTP bearer scheme. Whether a deployment requires a
token is a deployment matter; the contract does not describe cross-origin rules
or bind addresses.

## Project boards

With `task-result-history`, authorized clients use POST under
`/v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}`
for Take, Finish, Run and Take into chat. Run also requires `project-board-runs`.
Take into chat also requires `task-session-links`. The corresponding v1 POSTs
return 410 after access checks without changing state. Clients use the existing
v1 writes when the capability is absent.

Take requires `request_id`. Finish requires `request_id`, the exact ordinary
`worker_id` and a nonblank `summary`. These writes return the updated card and
the admitted worker or saved result. A receipt key belongs to the actor,
project and operation. Replaying identical input after access checks returns
the original receipt, even if the worker has since ended. Changing the target
or payload under that key conflicts.

Run and Take into chat return `worker_id` on fresh and replayed admissions.
Every fresh start moves the card into In progress, including starts from Done.

Servers advertising `task-run-skill` also advertise `task-result-history`,
`project-board-runs` and `skill-references`. On an enabled board,
`GET /board/run-skills?agent_id=agent-1&session_role_ids=role-a&session_role_ids=role-b`
lists the effective attached Skills for one prospective member. Repeat the
optional role key in the intended order when `session-roles` is supported.
Membership and board access follow Run. Each item contains the canonical
`skill_ref`, `name`, `description` and `origin`. A valid membership without
eligible attachments gets an empty list.

For task, bug, feature and improvement, a single-agent v2 Run can include
one of these references as `skill_ref`. The server prefixes the literal
opening user message with the Skill request. A malformed reference or
selection on a group or scenario returns `400 validation_error`. A fresh
request whose reference is no longer effectively attached returns
`409 board_run_skill_unavailable` without starting work. Authorized retries
compare the requested reference or its absence before checking current
attachments. The receipt, run history and corresponding result include
`skill_ref` and the captured `skill_name` together when selected.

Board and card reads include `active_workers` and `result_count`. A group
counts as one worker with its ordered roster. The v1 card `/results` read
uses standard pagination in descending commit order. Cursors belong to the
requested card and project. History includes textual failures and cancellations.
Only published scenario documents are eligible as launch attachments.

Preview providers add bounded read-only previews so a collapsed card is useful
before history is opened. With `task-result-history`, `recent_results` holds the
first `min(3, result_count)` entries in the same newest-first order as `/results`,
including failed and cancelled entries. Each entry has `id`, `created_at`,
`outcome`, available `author` and `worker` attribution, and `summary_excerpt`:
the first 120 Unicode code points of the summary, or the whole shorter summary.
A result without a summary omits the excerpt but keeps its slot.

With `task-artifact-references`, `output_artifact_count` counts authorized
published output links across every result, excluding inputs, and
`recent_output_artifacts` holds the first three or fewer in history then
per-result output order. Each entry names its owning `result_id` and carries the
resolved `artifact` reference with the same access rules and statuses as history.
Document bodies, snapshots and transcripts are never included. The independent
windows mean one result can contribute several links, and an older result's
outputs stay visible after newer results.

Both collections are arrays when supported, including empty ones. Field
presence signals preview support; older servers omit the fields, so clients keep
the existing count and on-demand history. Servers without artifact support omit
both output fields without hiding `recent_results`.

Check `GET /v1/info` for `project-kanban-board` and use the returned
`active_workspace_id`. Project boards start disabled, including on projects
with no directory. Send `{"board_enabled":true}` with
`Content-Type: application/merge-patch+json` to
`PATCH /v1/workspaces/{workspace_id}/projects/{project_id}` to enable a board.
Set the switch to false to suspend board access while keeping its contents.
Use the deployment's normal project authentication for all requests.

| Method | Suffix under the project URL | Use |
|--------|------------------------------|-----|
| GET | `/board` | Read the ordered columns, cards and allowed transitions |
| PATCH | `/board/columns/{column_id}` | Rename a column with a merge patch such as `{"label":"Building"}` |
| POST | `/board/cards` | Add a card with `creation_id`, `title` and optional `description` |
| GET | `/board/cards/{card_id}` | Read a card by its stable ID |
| POST | `/board/cards/{card_id}/take` | Start work with the negotiated workflow version |
| POST | `/board/cards/{card_id}/finish` | Finish work with the negotiated workflow version |

Servers advertising `project-board-runs` also include `task_type` on cards, accept it during
creation, and support a strict merge PATCH with `{"task_type":"bug"}`. The type defaults to
`task`; the accepted values are `task`, `bug`, `feature` and `improvement`. A run POST to
`/board/cards/{card_id}/runs` includes a caller-generated `launch_id`, the reviewed `task_type`,
and either `agent_id` for one participant or `agent_participants` for two to four. The card's
nonblank description becomes the exact first user message. Replaying the same launch ID and
input returns the original session; changed input conflicts. GET on the same path returns newest-
first history and marks deleted sessions unavailable. Successful edits and launches publish one
`board.updated` event.

Servers advertising `project-board-session-summaries` also advertise `project-board-runs`.
Board and single-card GET responses include `session_count` and `recent_sessions` for each card.
The count includes distinct launch sessions even after deletion or loss of access. The preview
uses each session's latest launch and returns up to three entries. Available sessions waiting
for the caller come first, followed by other available sessions with an active turn, then all
remaining entries. Within each group, sort by descending launch time and ascending session ID.
An empty card has a count of zero and an empty array. Mutation responses may omit both fields.

Preview entries and full history use launch times. Available entries include the current session
title and nullable `active_turn_id`, plus `waiting_for_user` when `user-input` is advertised.
Unavailable entries retain their identifiers and launch times and omit these session details.
Project and session authorization apply independently. Moving a session preserves the source
card's launch history and adds no launch to the destination project. The full history retains
its existing newest-first order and scenario status and result fields.

Ideas and Review require two to four memberships. Review requires
`scenario-runs-review`, which depends on both `scenario-runs-ideas` and
`project-board-runs`. Select the holder with the zero-based `holder_index` in
the ordered roster. Review's `max_rounds` accepts integers 1–10 and defaults
to 3. Replay compares the selected index and effective limit. The description
is the first draft. An attached `input_result_id` supplies a separate reference.

Use POST `/board/cards/{card_id}/runs/{launch_id}/comments/{comment_id}/close`
with a human credential and an empty request body. The first successful human
closure records accepted risk and one `board.updated` event. A replay returns
the committed decision. An author resolution or a run that ended before the
closure returns a conflict. Completed Review results have `kind: review` and
a `review` detail object. A missing kind identifies a legacy Ideas result.

Debate requires `scenario-runs-debate`, which depends on `scenario-runs-ideas`
and `project-board-runs`. Review support is independent. Launch with two to four
ordered memberships and optional `max_rounds` (integer 1–10, default 3) and
`input_result_id`. Replay compares the effective limit and reference along with
the ordered roster. Debate rejects `holder_index` and `max_proposals`. Board
creation, classification and launch requests specifying Debate require the
capability and receive `400 validation_error` when it is unavailable.

Session scenario progress carries `debate` with attributed ideas, exchanges,
failures and committed user input. Phases are `seed`, `critique`, `reply`,
`verdict`, `new_ideas`, `waiting` and `publication`. While waiting, the
status remains `running` and the step counts describe the last settled phase.
The session remains busy even when there is no active turn.

POST to `/board/cards/{card_id}/runs/{launch_id}/debate/continue` with a human
credential, the completed `round`, and arrays for `closures`, `constraints`
and `questions`. Each closure names an active idea once and gives a nonblank
reason. Empty arrays are valid. The server checks board access and scope before
replay and attributes edits to the authenticated human. The first acceptance
commits all edits, starts exactly one next round and emits one `board.updated`
event. An identical retry by that human returns current progress. Stop or
restart releases the session, with no publication or late dispatch.

Debate results use `kind: debate` with a `debate` detail object and empty
ranking arrays. The result retains the source card, the stop reason, surviving
and withdrawn ideas, exchange history, open dispute IDs and committed user
input. Round-zero ideas came from the independent seed phase. Ideas introduced
at the end of the last round are marked unexamined. The shared `failures` array
lists disclosure messages. Results remain readable and attachable after the
original chat is deleted.

A matching creation retry returns `201`, the same `Location` and the card's
current state. Use a new creation identifier for each intended card, including
cards with the same title. Column IDs, transitions and card references survive
renames. Any participant with access to the project can finish a card.

Tool-capable agent turns on an enabled board use the stored session project.
This also applies when `aodev run` or `aodev chat` continues a project session.
Use `project_board_inspect` to get the current column labels, card IDs and
transitions. Use `project_board_add` with a creation identifier and title,
then `project_board_take` or `project_board_finish` with a card ID as the
workflow allows. With `task-result-history`, an agent Take reuses the sole active
ordinary worker assigned to its membership on that card in the same session.
The result reports `reused`, and reuse preserves the worker, its original
session origin and the board event sequence. Multiple matches return worker
choices. Scenario-controlled assignments cannot be retaken or manually
finished. A fresh Take records the acting agent, and an explicit human Take
starts separate work. Eligible
turns with the bundled Skills can load `working-with-project-board` and the
individual add, take and finish guides through `load_skill`.

### Task and session links

Check for `task-session-links`, which requires `projects` and `project-kanban-board`.
Session detail and list include `task_link_count` and up to three `linked_tasks`. Board
and card reads include `linked_session_count` and up to three `linked_sessions`.
Counts are distinct endpoints, including unavailable endpoints. Tasks are sorted by latest
association descending, then card ID ascending. Sessions prioritize waiting, running, then
other sessions and sort within each tier by latest association descending, then session ID
ascending. The existing launch counts, previews and history retain their launch semantics.

Read complete pages at `GET /v1/sessions/{session_id}/tasks` and
`GET /v1/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/sessions`.
Each pair includes all events in descending time order, breaking ties by ascending event ID.
Origins are `run`, `creation`, `take` and `take_into_chat`. Each event has its own ID.
Message IDs refer to the linked session and are nullable. If a target is unavailable, omit
its live metadata and redact message IDs. A move or detachment keeps the original card owner.
Use `GET /v1/workspaces/{workspace_id}/board-cards/{card_id}` to resolve an unqualified
historical address to its canonical card and project IDs. Missing, disabled, inaccessible and
ambiguous cards yield the same 404.

POST to the qualified card path with suffix `/take-into-chat`. The body contains only
`session_id`, `request_id` and optional normal group `recipient_ids`. New admissions require
the chat to belong to the project. The input is the literal card title, followed by two
line breaks and the original description if nonblank. A successful admission takes Backlog
work as the caller, starts an ordinary turn and records the link. The 202 response includes
the Turn with its user message ID and Location. Matching requests replay that admission
after an access check. A deliberate repeat uses a new request ID.

## OpenSpec projects

Check `GET /v1/info` for `openspec` and use the returned `active_workspace_id`.
OpenSpec support starts disabled on every project. A project must have a
directory and that directory must contain an `openspec` directory. Enable it by
sending `{"openspec_enabled":true}` with
`Content-Type: application/merge-patch+json` to
`PATCH /v1/workspaces/{workspace_id}/projects/{project_id}`. Enabling also
checks the installed CLI in the project directory against the supported range
reported by reads. A failed check leaves the project disabled and returns
`409 openspec_cli_unavailable` or `409 openspec_version_unsupported`. Set the
switch to false to suspend reads.

Reads live under `/openspec` on the project URL and require the opt-in:

| Method | Suffix under the project URL | Use |
|--------|------------------------------|-----|
| GET | `/openspec` | Compatibility, active changes and available actions |
| GET | `/openspec/changes/{change_name}` | One active change with artifacts, tasks and delta capabilities |
| GET | `/openspec/changes/{change_name}/artifacts/{artifact}` | Proposal, design or tasks text |
| GET | `/openspec/changes/{change_name}/specs/{capability}` | One delta spec text |
| GET | `/openspec/archive` | Archived changes |
| GET | `/openspec/archive/{change_name}` | One archived change in the active change shape |
| GET | `/openspec/archive/{change_name}/artifacts/{artifact}` | Archived proposal, design or tasks text |
| GET | `/openspec/archive/{change_name}/specs/{capability}` | One archived delta spec text |
| GET | `/openspec/resolve` | Canonical change or artifact reference and optional Tasks section metadata |

A read of a disabled project returns `404 openspec_unavailable`. An unknown
change or file returns `404 openspec_change_not_found` or
`404 openspec_file_not_found`. Reads resolve only inside the project's own
`openspec` directory: store declarations, global defaults and symbolic links
are not followed. A change's `.openspec.yaml` supplies `schema`, `created`,
`goal` and `skip_specs`; unknown files and keys are ignored. Active and archived
summaries and details expose the declared `created` as an optional nullable
calendar date (YYYY-MM-DD). Missing or invalid dates are unknown. The separate
`modified_at` field is a timestamp. A task is a
Markdown list item carrying a checkbox, and only `x` or `X` marks it complete.
Artifact workflow status is derived only for `spec-driven`; other schemas
report `unknown` status and still list the files. Reads are bounded in size.

The resolver requires the `openspec-artifact-references` capability in
addition to `openspec`. Use `?change=add-greeting` for an exact current change
or `?change=2026-12-20-add-greeting&archived=true` for an exact archive entry.
Set `artifact` to `proposal`, `design`, `tasks` or `specs` to address an
artifact. With `specs`, the optional `capability` names one exact delta. A
bare `specs` selection includes the empty or skipped state. With `tasks`,
the optional `section` names one heading. Query fields are single-valued.

For a former active name, use `?change=add-greeting&lookup_archive=true`.
This searches only the archive, comparing full names and names after one
valid YYYY-MM-DD prefix. A `created=2026-12-09` hint excludes conflicting
declared creation dates and retains unknown dates. An ambiguous match returns
`archive_candidates` ordered by full name. The resolver checks the artifact
after choosing the archive. The canonical response contains the project ID,
the exact reference, and the declared creation date when known.

Tasks text reads on reference-capable servers also return `sections` in
source order. Each descriptor exposes the key, heading text and one-based
source line for a level-two ATX heading outside fenced code. A heading like
`2. Verify greeting` has key `2`. Other headings use their trimmed text.
An ambiguous section returns `section_candidates` in source order.

The `openspec` state lists actions with their `command` (a project command
template such as `/opsx-apply`), `available` and, when unavailable, the
`reason`. Start an action by submitting a turn in the current session with the
command and the change name as its argument. The extension adds no agent
tools, prompts or Skills.

## Session and Turn Lifecycle

- `createSession` returns `201` with the session and a `Location` header.
  Send `agent_id` to select an active agent on implementations advertising
  `agents`. Unknown and archived agents return `404 agent_not_found` and
  `409 agent_archived`, respectively.
- The deprecated inline form accepts `backend_id` and optionally
  `system_prompt`, `max_steps`, and `model`. The prompt defaults to an empty
  string and the step limit defaults to `100`. An explicit model must match the
  selected backend's configured binding. Both forms accept an optional `title`.
  Mixing inline fields with `agent_id` returns `400 validation_error`.
- Servers advertising `session-roles` also accept optional `session_role_ids`
  in both creation forms. The array holds active global role IDs, defaults to
  empty and collapses repeats in first occurrence order. `null`, a non-array or
  a malformed ID returns `400 validation_error`; unknown and archived roles
  return `404 role_not_found` and `409 role_archived`. A failed request creates
  no session. Assignments are immutable: `updateSession` rejects
  `session_role_ids` and `agent_role_ids` with `400 validation_error`.
- Servers advertising `agents` include the persisted `agent_id` and the
  current configuration in `agent`. Existing sessions resolve the current
  agent settings and attached Skills on each read and turn. A null model uses
  the backend default. An unrecoverable historical agent is returned
  as `agent: null` with its stored reference. The `listSessions` agent filter
  accepts the returned reference and preserves historical filter matches.
  With `session-roles`, every representation also carries `agent_role_ids`,
  `session_role_ids` and `unavailable_session_role_ids` as arrays. The agent
  object still describes only the agent's own configuration.
- `createTurn` returns `202` immediately with a `Turn` (status `running`) and
  the id of the appended user message. Progress is observed through
  `streamTurnEvents`. Closing or losing that connection does NOT cancel the
  turn; a client may reconnect any number of times.
- Cancellation is explicit via `cancelTurn` (idempotent; returns the turn).
- `updateSession` applies a JSON merge patch. `title` is mutable, and a
  `title` of `null` clears it. Implementations advertising
  `session-project-move` (which requires `projects`) also accept `project_id`:
  an opaque ID assigns or moves the session, `null` removes membership, and
  omission preserves it. The server validates the whole patch and applies its
  fields atomically. An inaccessible destination returns `404 project_not_found`;
  a membership change during active work returns `409 session_busy`. Without
  the capability, supplying `project_id` returns `400 validation_error`.
- At most one turn is active per session; `createTurn` on a busy session fails
  with `409 session_busy`.
- A turn ends in exactly one terminal status: `finished`, `failed` or
  `cancelled`. A failed turn carries `reason`, `error_kind` and `detail`.
  When a producer is attributable, both the failed turn and its terminal event
  carry that identity in `source`. Backend failures identify the turn agent.
  Recall events identify the memory implementation, and recall failures use it as their source.
  Documented failure reasons include `backend_error`, `tool_error`,
  `session_not_found`, `max_steps_exceeded`, `session_conflict`, `storage_error`,
  `event_limit_exceeded` (the turn produced more events than the per-turn cap),
  `server_shutdown` (the turn was ended by graceful shutdown) and
  `server_restarted` (a running turn was left behind by a previous process).
  `tool_error` describes failed turns recorded by earlier releases. Current loops deliver
  tool failures as `[tool error]` results and continue the turn; `tool_error` invocation
  turns identify the resolved tool and lookup turns identify the registry in `source`.
  Clients MUST tolerate unknown reasons.

## Session Commands

Servers supporting the command operations advertise `session-commands` in
`getInfo`. All command operations use the session's current agent, workspace,
and project, as well as the viewer's access.

- List effective commands with `GET /v1/sessions/{session_id}/commands`. The
  paginated catalog includes each command's name, description, kind, nullable
  argument hint, and source.
- Invoke a command with `POST /v1/sessions/{session_id}/commands`. For example,
  send `{"name":"search","arguments":"release notes"}`. Names are case-sensitive
  and can include a nested path such as `team/review`.
- Submit input with `POST /v2/sessions/{session_id}/turns`. The payload
  `{"text":"/search release notes"}` is equivalent to the structured search
  invocation. A doubled leading slash submits literal text after removing one
  slash. Typed `content` parts and input on the existing v1 turn operation are
  literal. Use turn overrides with ordinary input.
- An accepted command returns `202` and an invocation ID. For a template, the
  receipt includes the new turn and its URL in `Location`. Its expanded text is
  stored as the user message, with optional `command` provenance. Follow model
  output through the usual turn stream. A system action runs in the harness.
- Open `GET /v1/sessions/{session_id}/events` before submission to observe
  live events. Match `command.invoked` and the system action's
  `command.completed` or `command.failed` by invocation ID. A running system
  action starts with status `running` and finishes with `done` or `failed`.
  Search hits and compaction results carry typed data.
- Send the last SSE ID in `Last-Event-ID` to resume retained delivery. If
  replay returns `410 events_expired`, open a fresh stream and read paginated
  history at `GET /v1/sessions/{session_id}/commands/invocations`. Result
  payloads require current access to their source for both replay and history.

## Structured User Input

Implementations that can pause a turn for structured questions advertise
`user-input` in `getInfo` and include `waiting_for_user` in every Session
representation.

- `listPendingUserInput` at `GET /v1/sessions/{session_id}/user-input` returns
  the pending request visible to the caller in an `items` array with zero or one
  item, independent of event stream retention. The existing active turn stays
  reserved while waiting; `createTurn` and `deleteSession` fail with
  `409 session_busy`.
- `answerUserInput` at
  `POST /v1/sessions/{session_id}/user-input/{request_id}/answer` submits one
  entry per question: either distinct selected option identifiers or nonblank
  free text, never both. `dismissUserInput` at `.../dismiss` declines the entire
  request and takes no body. Both return `202` with a `request_id`, `turn_id`
  and `outcome` receipt and resume the original turn asynchronously; the
  outcome reaches the model as one tool result linked to the original call.
- Invalid submissions return `400 validation_error` and leave the request
  pending. An unknown request (or one outside the session or unavailable to the
  caller) returns `404 user_input_not_found`; a request the caller could act on
  that is already answered, dismissed or cancelled returns
  `409 user_input_not_pending`. Retries and races can never append a second
  result.
- Questions and options carry stable opaque identifiers and literal untrusted
  display data. The transport conveys no permission or approval.

## Change Plans

Implementations offering HTTP review advertise `change-plans` in `getInfo`.
The operations use the deployment's bearer authentication policy. The server
resolves the human viewer and limits plan visibility and decisions to the
reviewer bound at submission. The apply and decline operations are available
through the user API. Agents submit plans through their opted-in tool.

- `GET /v1/change-plans` lists the reviewer's plans across sessions.
  `GET /v1/sessions/{session_id}/change-plans` filters to one accessible
  session. Both use standard pagination and order by `created_at` and ID,
  latest first. Cursors are tied to the reviewer, list scope and status
  filter. The default `status=pending_review` lists undecided plans.
  `status=applied` lists completed applications.
- `GET /v1/change-plans/{plan_id}` returns the stored provenance, plain-text
  summary and lifecycle status. Treat the summary as literal untrusted text.
  `validation_state=validated` describes the submission check. Current
  authority, references and targets are checked again on apply.
- `POST /v1/change-plans/{plan_id}/apply` and
  `POST /v1/change-plans/{plan_id}/decline` take no request body. A body
  returns `400 validation_error`. The server records the original approval
  before applying items. An interrupted apply can resume under that approval.
  Apply and decline exclude each other. A decision on a closed plan, or a
  decline after approval was claimed, returns `409 change_plan_not_pending`.
  Use plan detail to recover an already recorded result.
- A completed apply returns `200` and sets the status to `applied`. Its
  outcomes appear in proposal order, with one of `created`, `conflict`,
  `skipped_dependency` or `failed` for every item. Item failures and conflicts
  appear in this report. Independent creations can still succeed. Applied
  detail retains the original approver and item outcomes after restart or
  deletion of the originating session. The overall applied list continues to
  include these records. Decline returns `200` with status `declined`.

### Configuration plans

Servers advertising `change-plan-edits` support the typed
`ConfigurationPlanSubmission` tool argument. Each item has a unique key,
an operation, a resource kind and strictly typed fields. Updates identify
their target by opaque ID, except managed configuration, which is a logical
server resource. Backend creation supplies the ID of the new entry. A
same-plan reference creates a dependency. Null on
settings with inheritance resets the explicit value. A boolean false is a
stored decision. The agent receives a receipt or safe diagnostics.

The bound human reviews these plans at `/v1/configuration-plans` and
`/v1/sessions/{session_id}/configuration-plans`. Read a plan at
`/v1/configuration-plans/{plan_id}`. Its immutable review contains operations,
before and after values, affected resources, pinned exceptions and restart
requirements. Pending detail may include a live advisory conflict assessment.
Treat text in the review as literal data.

The reviewer's bodyless `POST` to the detail URL followed by `/apply`
acknowledges support for configuration edits and approves the exact stored
plan. A body returns `400 validation_error`. Apply rechecks authority and
reviewed state. Outcomes include `created`, `updated`, `conflict`,
`failed` and `skipped_dependency`. Bodyless `POST` to the detail URL
followed by `/decline` records a decline. Closed plans remain available
through detail and history filters. Applied plans remain in the overall
history after their originating session is deleted.

Legacy create-only tool submissions remain under `/v1/change-plans`.
Each route family lists and accepts decisions only for its own plans.
Requests for plans from the other family return `404 change_plan_not_found`.
List cursors are bound to the route family as well as the reviewer, scope
and status filter.

### Session events

`GET /v1/sessions/{session_id}/events` uses `event:`, `id:` and `data:`.
It sends heartbeat comments at least every 15 seconds and stays open across
turns. Events are visible to the bound reviewer after the corresponding
transition is committed. Change plan `data:` objects carry `type`, `plan_id`,
`session_id`, `turn_id` and `status`. The types are
`change_plan.submitted` (`pending_review`), `change_plan.applied` (`applied`)
and `change_plan.declined` (`declined`). With `change-plan-edits`, the
separate `configuration_plan.submitted`, `configuration_plan.applied` and
`configuration_plan.declined` event types carry the same metadata and
statuses. Both families share the ordered session stream and replay cursor.
Implementations advertising
`session-panel` also deliver `board.updated` for the session's project after a
successful board mutation. A `board.updated` object carries `type`,
`session_id` (the receiving session) and `project_id`, and no board data, so
clients refetch the board. Implementations advertising `openspec` also deliver
`openspec.updated` for the session's project after enabling or disabling
OpenSpec support and after an observed turn writes a change; it carries the
same `type`, `session_id` and `project_id` fields and no OpenSpec data, so
clients refetch the OpenSpec state. Clients ignore unknown event types.

Start a fresh stream, fetch the pending list, and reconcile buffered events
by plan ID using plan detail. On reconnect, send the last received SSE ID
unchanged as `Last-Event-ID` to replay later retained events in order. IDs
are opaque and bound to the session and reviewer. If the server returns
`410 events_expired`, open a fresh stream and read the pending list and plan
detail to recover current state.

## Agents and Memory

Implementations that support the Agent lifecycle and session creation by agent
reference advertise `agents` in `getInfo`. Agent operations use bearer security.
`POST /v2/agents` (`createAgent`) returns `201` and a `Location` header for
`/v1/agents/{agent_id}`. `getAgent` returns the record by ID. `listAgents` returns records in ascending ID order with opaque cursor
pagination, including archived records.

`PATCH /v2/agents/{agent_id}` (`updateAgent`) accepts a JSON merge patch
containing configuration fields.
Omitted values are preserved, and `model: null` selects the backend default.
Names are trimmed and compared case-sensitively among active agents. Archival
releases the name for reuse. `archiveAgent` is idempotent and returns the
archived record. Existing sessions can still run turns after archival.

Servers advertising `memory-permissions-v2` use v2 Agent and Role create and
patch routes. Their corresponding v1 POST and PATCH return
`410 memory_permissions_version_retired` after authorization. The problem
detail gives the replacement route and the retired request performs no write.
Reads, archival, role duplication and role restoration use v1.

The four memory permissions are `memory_read`, `memory_add`, `memory_update`
and `memory_delete`. Read grants listing, search and direct reading. Use these
keys in `memory_tools`, in the `tools` settings map and in settings read-back.
`memory_search` and `memory_list` in selections or overrides return
`400 validation_error`. An omitted Agent selection inherits on create and
preserves the selection on patch. An explicit empty array clears the selection.
Null, duplicates and unknown keys in the array are invalid.

Memory is available through the turn lifecycle. Servers advertising
`memory-write-v2` accept text and optional metadata at
`POST /v2/memory/entries` or `POST /v2/sessions/{session_id}/memory/entries`.
The harness resolves scope and provenance from runtime context. Create returns
`201` for a new entry and `200` when an active entry with identical text and
scope is reused. `PATCH /v2/memory/entries/{entry_id}` accepts text or metadata.
On those servers the corresponding v1 POST and PATCH return
`410 memory_write_version_retired`. Existing v1 Memory reads and soft
deletion address the same store.

Every Memory entry response includes `source` with nullable `workspace_id`,
`project_id`, `session_id`, `turn_id`, `agent_id`, `user_id`, `backend_id`,
`model` and `method`. Null denotes unavailable or unrecorded context, including
unknown fields on historical entries and built-in documents. New stored records
identify their creation method as `tool`, `automatic`, `compaction` or `api`.
HTTP creates record `api` and leave the inference fields and turn ID null.
Client metadata is stored separately. Reusing an entry, updating it or
soft-deleting it preserves its creation source.

## Event Stream

`streamTurnEvents` uses standard server-sent events: `event:` is the event
type, `id:` is a sequence number unique and increasing within the turn, and
`data:` is a JSON object. The server sends a comment line as a heartbeat at
least every 15 seconds and closes the stream after the terminal event. A client
reconnects with `Last-Event-ID`; the server replays everything after it. Events
of a running turn are retained and SHOULD be retained for at least 5 minutes
after the turn ends; a request for events no longer retained fails with
`410 events_expired`. Events are not persisted by this version; only messages
and the turn record are durable.

`model.requested`, `model.delta`, `model.responded`, `tool.called` and
`tool.returned` each carry an `author` with `kind` and `id`. When an event
embeds a message, its author equals the persisted message author. A
`tool.called` author identifies the caller, and its optional `tool_author`
identifies the resolved executor. The call id links the call and result.
If a client-mode tool call fails, `tool.returned` carries a short diagnostic
authored by the client executor and the turn continues. Every remaining call in
the same assistant message is still invoked and answered; only an assignment
disposition stops the batch and records skipped replies in session history.

Implementations advertising `user-input` stream `user_input.requested` after
the request is durable and `user_input.resolved` after its resolution commits.
Both carry the same `request` object as discovery with the original `turn_id`;
the resolution event also carries `outcome`. The stream stays open with
heartbeats while waiting. After a restart whose replay is gone, a reconnect
fails with `410 events_expired`; the client recovers the wait from
`listPendingUserInput` and opens a fresh stream for subsequent events.

Implementations advertising `tool-approvals` stream `tool_approval.requested`
for a tool call that needs user authorization and `tool_approval.resolved` after
the authenticated user answers it. Each event carries the runtime-issued
`approval_request`; the resolution also carries `approval_outcome`. The
`answerToolApprovalRequest` operation accepts `allow_once`,
`allow_in_session` or `deny`. Structured `ask_user` answers are informational
and never authorize tool calls. `tool.called` carries `approval_id` only when
dispatch used an active reusable approval. Approval lookup follows current
policy and effective tool availability checks. `listPendingToolApprovalRequests`
at `GET /v1/sessions/{session_id}/tool-approval-requests` returns the persisted
pending requests and is authoritative after chat open or reconnect; events only
notify clients that state changed. Each request is stored with its session,
participant, turn, tool call and canonical tool identity before the requested
event is sent. The first answer wins, an identical retry returns its original
resolution, and a conflicting retry returns `409 tool_approval_not_pending`.
Cancellation or turn failure closes pending requests. On restart, requests for
interrupted turns expire before answers are accepted, so a late answer cannot
execute the call.

Servers advertising `project-board-edit-approval` also advertise
`tool-approvals` and `project-kanban-board`. An edit request has
`eligible_for_reuse: false` and a persisted `board_card_edit` preview in
both the pending listing and the turn stream. The preview identifies the
project, card and reviewed revision. Its literal unified diffs are ordered
by title, task type and description and cover only changed fields. Explicit
nulls in the before and after values represent an absent description.

Only the intended authenticated user can decide a board edit. Send
`{"decision":"allow_once","preview_id":"…"}` to commit the exact proposal.
Denial may omit the preview ID. A mismatched supplied ID, a missing ID on
acceptance, an ID on an ordinary approval or extra fields return
`400 validation_error`. A reusable decision returns
`409 tool_approval_ineligible`. An answer to a closed or stale review
returns `409 tool_approval_not_pending`, with identical recorded decisions
replayed unchanged. The approval resolution and card update commit together.
An intervening card mutation closes earlier proposals as stale.

`GET /v1/sessions/{session_id}/board-edit-reviews` uses session access and
retention rules. It pages terminal reviews newest first by resolution time
and descending request ID. Each review retains its original comparison and
call bindings. The turn's `tool_approval.resolved` event includes
`edit_outcome` for these requests. Stale edits have lifecycle status
`failed` and edit outcome `stale`.

## Conformance Backend Profile

To test turns deterministically without a model, an implementation started in
conformance mode exposes a backend with id `conformance`:

- The reply contains the text of the last user message, delivered in at least
  two `model.delta` events.
- A user message starting with `/tool <name> <rest>` causes one tool call,
  its result and a final reply. The reserved `fail` tool resolves successfully
  and then fails during invocation with the tool reply
  `[tool error] The conformance tool failed as requested.` without failing the
  turn.
- A user message `/fail` makes the backend fail.
- A user message `/slow` keeps the turn running until it is cancelled.
- A user message `/slow-after-text` emits a visible partial answer and then
  keeps the turn running until it is cancelled. This exercises partial-output
  cancellation without relying on generation timing.
- A user message `/think <text>` emits `<text>` as reasoning before the normal reply.
- A user message `/approval <case>` emits a tool call that suspends for the
  `tool-approvals` decision flow. `echo-a` and `echo-b` expose the same display
  name from distinct canonical integration identities; `command` is marked as
  able to run arbitrary commands and is never eligible for reuse; `forbidden`
  is disallowed by current effective policy and must not execute, even if an
  approval record exists. The fixture completes the tool call after an accepted
  one-off or reusable decision and can be repeated to inspect reuse and call
  attribution.
- With `project-board-edit-approval`, `/board-add <json>` emits one
  `project_board_add` call using the object as arguments. `/board-edit <json>`
  emits one `project_board_update` call and waits for its exact review.
  Each fixture finishes after one tool result. Two project sessions can use
  the same card ID and different edit fields to exercise the same revision.
  `/board-edit-after-input <json>` asks an informational question before
  proposing the board edit. Its answer does not decide the review.

This profile is documented so that conformance suites can test turn behavior
without a real model and with deterministic results.

### OpenSpec fixtures

An implementation started for OpenSpec conformance seeds these directories in
the active workspace and uses a deterministic CLI version probe, so the suite
stays HTTP-only:

- `openspec-fixture` contains `openspec/changes/add-greeting/{proposal.md,design.md,tasks.md,specs/greeting/spec.md}`
  and `.openspec.yaml`. `tasks.md` has two complete and one open checkbox item
  and one plain list item. The active changes cover quoted, unquoted, invalid
  and absent creation dates. `openspec/changes/archive/2026-12-20-old-change`
  contains a proposal and a tasks file and declares a creation date of
  `2026-12-09`. The probe reports `2.5.0` here.
- The archive also contains `2026-12-20-add-greeting` and
  `2026-12-22-add-greeting`, declaring creation dates `2026-12-05` and
  `2026-12-07` respectively. The first has `greeting` and `welcome` deltas
  and Tasks with section keys `2`, `3` and `3`. The second has a design.
  `2026-12-24-missing-date` contains a proposal and has no creation metadata.
  The active `add-greeting` Tasks document has keys `1` and `Проверка`.
- `openspec-fixture-unsupported` has the same layout, and its probe reports
  `1.16.1`.
- `openspec-fixture-no-cli` has the same layout, and its probe is unavailable.

The suite enables these fixture projects, reads state, a change, an artifact
and the archive, requests an unknown change and a disabled project, and
subscribes to a session stream while enabling and disabling OpenSpec support.


## Participants and authors

A participant is identified by the pair `kind` and `id`. Known kinds include
`human`, `agent`, and `tool`. Kinds are extensible and clients MUST tolerate
unknown kinds. Participant ids are opaque. Tool identities distinguish the source
and producer, even when tools share a name.

The server assigns message authors. Clients do not supply authors in turn
requests. The author identifies the producer of the message content, while
`tool_call_id` connects a tool result to its call. Session participants are
derived from the configured agent and all persisted message authors.
`GET /v1/me` returns the authenticated viewer as a participant.

Every full Session response also carries `session_participants`: exactly one
`user` and one `agent` membership created with the session. Each has an opaque
membership `id` unique within the session; the agent membership carries
`agent_id` and, with session-roles, the ordered `session_role_ids` that own the
chat's role selection. Membership IDs are stable for the session's lifetime,
survive agent edits and archival, and confer no permissions. The two lists are
independent: `participants` remains author-derived and may include tools, while
`session_participants` never changes.

Messages, output tool calls and participant-produced turn and session events
carry an optional `participant_id` referencing that membership. The field is
omitted for system, automated and cross-session input, memory recall, project
broadcasts and delegation records. It never replaces `author`, `source`,
`tool_author` or provenance: a tool result keeps its executor author while its
`participant_id` identifies the invoking agent. Client input is strict:
`session_participants` is rejected in session creation and patch bodies, and
`participant_id` is rejected in turn input.

## Skills

Implementations advertising `skills` expose protected createSkill, listSkills,
getSkill, updateSkill, and deleteSkill operations under /v1/skills. Create
returns 201 with Location, read and merge patch return 200, and delete returns
204. Listing uses ascending opaque IDs and the shared limit/cursor shape.
Requests require name, description, and body on creation. Project labels are
reserved nullable metadata. Only project_label accepts null in a patch.

Managed names are globally unique, case-sensitive, and trimmed at both ends
using Python str.strip() whitespace semantics. This includes tabs, line breaks,
nonbreaking spaces, and U+001C–U+001F. Internal whitespace remains significant.
Existing duplicate records remain editable when their comparison name is kept.
The portable trim set is U+0009–U+000D, U+001C–U+0020, U+0085, U+00A0,
U+1680, U+2000–U+200A, U+2028–U+2029, U+202F, U+205F, and U+3000.

Skill problems use skill_not_found (404), skill_name_conflict (409), and
skill_in_use (409). Attachments from archived agents still block deletion.
With `agent-roles`, positive managed Skill overrides on agents and roles block
deletion even on archived records or when an agent disables the inherited role
selection. An explicit exclusion or selection solely by release defaults permits
deletion. A new explicit selection of a missing managed Skill returns skill_not_found.
Validation uses validation_error (400) with offending field locations.

Agent responses include ordered unique managed `skill_ids` when `skills` is advertised.
With `skill-references`, Agent responses also include ordered `skill_refs` and selectable
Skill resources and disk catalog entries publish their canonical `skill_ref`. Logical
paths use `/<name>`, `/<workspace-id>/<name>`, or
`/<workspace-id>/<project-id>/<name>`. Names are trimmed and percent-encoded as UTF-8
segments. Paths are case-sensitive. Multiple eligible attachments with the same name resolve
in project, workspace, global order.

Send one attachment field per Agent write. `skill_refs` replaces the full list.
`skill_ids` replaces the managed subset. Omission preserves attachments on PATCH, and
an empty array clears the corresponding list. Null, duplicates, malformed paths, and
out-of-scope attachments return `400 validation_error`. Unknown references return
`404 skill_not_found`. Rejected writes leave the agent unchanged. Existing selectors
beginning with `/*/` can only be retained or removed using `skill_refs`.

Session responses expose current full managed Skill values under `agent.skills`. Skill
edits and attachment changes apply from the next turn.

## Agent roles

Check `GET /v1/info` for `agent-roles`. Roles are global. All role operations
use the deployment's normal bearer authentication policy.

| Method | Path | Use |
| --- | --- | --- |
| GET | `/v1/roles` | List active roles |
| POST | `/v2/roles` | Create a role with a trimmed, case-sensitive name and return its v1 URL in `Location` |
| GET | `/v1/roles/{role_id}` | Read an active or archived role |
| PATCH | `/v2/roles/{role_id}` | Edit an active role |
| GET | `/v1/roles/{role_id}/agents` | List references, including archived agents and agents in other workspaces |
| POST | `/v1/roles/{role_id}/duplicate` | Copy explicit choices from either an active or archived role under a new name |
| POST | `/v1/roles/{role_id}/archive` | Archive an unreferenced role |
| POST | `/v1/roles/{role_id}/restore` | Restore a role with its original ID and an optional replacement name |
| GET | `/v1/agent-defaults` | Read applicable release defaults and the event-saving policy fallback |

Role and reference lists use standard pagination. Use `include_archived=true`
to include archived roles. The defaults and role detail reads accept an
optional `workspace_id` for the active workspace. Omit it for global defaults.
An unknown role returns `404 role_not_found`. An active name collision returns
`409 role_name_conflict`. Archiving a referenced role returns `409 role_in_use`.
An archived role cannot be edited or assigned (`409 role_archived`).

Create an agent with `{"name":"Reviewer","backend_id":"stub","settings":{}}`
to inherit defaults without a role. The same create body with `settings`
omitted uses legacy defaults for Skill, integration and other settings.
The memory selection still inherits when omitted on the v2 route. The v1 reads
continue to expose the selection fields. A write may supply layered settings or legacy selections.
Combining them returns `400 validation_error`.

On PATCH, send a merge patch like
`{"settings":{"role_id":null,"overrides":{"tools":{"memory_read":null,"memory_add":false}}}}`.
This clears the role, resets the read permission to its parent and pins the
add permission off. Omitted leaves retain their previous values, including
explicit pins that happen to equal inherited values. On a layered agent, legacy
replacements pin current items only in the supplied groups and preserve
membership.

Agent reads identify the current role and expose defaults, role choices,
resolved role values, agent choices, and the final configured values. Ordered
selection precedence is returned separately. Configured choices remain
visible when backend support, server configuration or the session context
makes a capability unavailable.

## MCP integrations

Servers with `mcp-integrations` also advertise `integrations` and `agents`.
The separate MCP catalog preserves the native integration API. MCP management
requires an authenticated operator. Deployments with multiple principals must
deny nonoperators with `403 mcp_operator_required`. The single-operator
deployment requires its configured bearer token for these operations.
The OAuth callback authenticates the pending operator flow with its
single-use state and connection ID.

| Method | Path under /v1 | Use |
|--------|----------------|-----|
| GET, POST | /mcp-integrations | List and register connections |
| GET, PATCH, DELETE | /mcp-integrations/{integration_id} | Inspect, edit and remove |
| POST | /mcp-integrations/{integration_id}/test | Test using an independent probe |
| POST | /mcp-integrations/{integration_id}/refresh | Discover and publish a complete snapshot |
| GET | /mcp-integrations/{integration_id}/tools | Inspect the last complete snapshot |
| POST, DELETE | /mcp-integrations/{integration_id}/authorization | Begin OAuth consent or disconnect |
| GET | /mcp-integrations/{integration_id}/authorization/callback | Complete the pending OAuth flow |

Configuration status is `untested`, `ready`, `authorization_required` or
`unavailable`. A test or refresh reports upstream failures through status
and a sanitized diagnostic. It owns its connection independently of active
sessions. Failed refreshes preserve the last complete catalog. The catalog
revision identifies the configuration for which discovery succeeded.
Status and discovery timestamps describe probe results, independently of
whether an agent currently has a connection open.

For stdio and Streamable HTTP, `call_timeout_seconds` is a JSON integer from
1 through 86400. Creation without it uses 330 seconds. An edit that omits
the field preserves the current value. Null, booleans, strings, fractional
values and out-of-range numbers fail validation. List and detail return the
effective value. This deadline covers a submitted tool call, including time
spent receiving progress, and is independent of idle cleanup and setup.
Changes apply to subsequent calls.

A submitted call that exceeds the deadline returns a tool error through the
normal event and history surfaces. The sanitized error identifies the aodev
deadline and configured duration and warns that side effects may already
have occurred. The affected connection is discarded and the call is never
replayed automatically. Recognized upstream Blender bridge and CLI timeouts
also warn of uncertain completion and identify the upstream cause. Bridge
unavailability is reported separately. These messages omit private upstream
details and credentials.

Registration stores settings without launching commands. An edit is atomic.
The transport object is replaced as a typed variant when supplied. Secret
fields omitted from an edit retain their bindings only while the executable,
origin and applicable authorization target remain the same. Explicit null
clears a secret. Environment names and credential presence may be read,
but values and OAuth tokens are write-only. A deployment may explicitly
trust local destinations for testing. OAuth discovery, token requests and
redirect destinations follow the same destination restrictions.

Missing resources return `404 mcp_integration_not_found`. Invalid fields
return `400 validation_error`, and invalid, expired or reused callback state
returns `400 mcp_invalid_oauth_state`. Removing an explicitly referenced
connection, including archived records and exclusions, returns
`409 mcp_integration_in_use`. Obsolete configuration revisions return
`409 mcp_revision_conflict`. Inaccessible credential storage returns
`503 integration_credential_unavailable`.

Ordered integration IDs can include both catalog types. Layered release
defaults select all native entries and no MCP entries. Role and agent
overrides can pin either choice, including explicit false exclusions.
Resetting a pin with null inherits the parent layer. A newly registered MCP
connection defaults to off in every layer unless explicitly enabled.
Legacy agent creation without an integration selection retains its empty
selection semantics. Legacy patches that omit the integration group preserve
the saved selection. Explicit replacement selects only the supplied IDs.

## Task relations

`task-relations` requires `project-kanban-board`, `task-result-history` and
`project-board-edit-approval`. Board snapshots and scoped card reads include
`relations` and `blockers`, each empty when no entries apply. Older servers may
omit both. A link has one opaque ID shared by both endpoints. Its `direction`
is relative to the card being read: `derived_from` and `produced`,
`depends_on` and `blocks`, or `related_to` on both endpoints. Each entry
provides the reason, creation time, and peer ID, title and column ID.
Source worker and result selectors apply only to provenance. Pending worker
origins resolve to the worker's exact terminal result, regardless of outcome.
Origin session and message IDs are persisted, with inaccessible references
omitted from reads after access changes or deletion.

Every fresh v2 Take, Take into chat and Run (including scenario Runs) requires
all direct prerequisites to be in the stable Done column. HTTP 409
`board_dependency_blocked` includes every unfinished prerequisite under
`blockers`, using the same objects as card reads. The rejected admission writes
nothing. Authorized identical receipt retries return the original receipt.
Finish and continuation of existing work do not perform a fresh admission.
Legacy workflow retirement still applies.

The structured `board_dependency_cycle` tool diagnostic contains `code` and
`cycle`. Each step in `cycle` contains `id` and `title`. The path starts
with the proposed dependent followed by its proposed prerequisite and follows
existing dependencies back to the dependent, including both copies of that
card. A self-dependency lists the same card twice. Only accessible endpoints
are disclosed. Each effective board mutation produces one durable
`board.updated`, including a creation with several relations or terminal work
that resolves provenance. Retries, rejections and no-op duplicates emit none.

A protected relation mutation uses `relation_preview` on the
`tool_approval.requested` event and the pending approvals read. Ordinary card
edits continue to use `preview`. A relation preview binds the same session,
caller, membership and exact call as ordinary approvals. It shows the agent,
project, both endpoints, revisions, relation kind and direction, rationale,
blocking effect, and any provenance or relation ID. The intended user decides
through the existing approval answer endpoint, using `allow_once` or `deny`
with the matching `preview_id`. Identical retries return the original
resolution. Reusable approvals and informational responses cannot decide the
review. The accepted response includes `relation_preview` and
`relation_outcome`. The terminal `tool_approval.resolved` event carries the
same preview in `approval_request`, the relation outcome, and the complete
`cycle` when a concurrent dependency closes a cycle. In that case an approval
answer returns HTTP 409 `board_dependency_cycle` with the same path.

## Task artifact references

`task-artifact-references` requires `task-result-history`, `project-kanban-board`,
`project-board-edit-approval` and `openspec-artifact-references`. Authorized board
and card reads include `input_artifacts`. Result history and nested card results
include `output_artifacts` for the exact result. A supported owner with no links
has an empty array. Older servers may omit these fields.

An input belongs to its card. An output belongs to a particular result. A link
contains its stable ID, creation time, `kind: openspec`, canonical `reference`
and `status`. A reference such as
`{"change":"add-greeting","archived":false,"artifact":"tasks","section":"2"}`
addresses the exact Tasks section in Current. After a verified archive move,
the canonical reference carries the full archive name and `archived: true`.
`change_created`, `reason`, accessible origin IDs and `section_heading` are
optional. Status is `available`, `unavailable` for an inaccessible target, or
`ambiguous` when identity or the selector cannot be resolved uniquely.

GET `/v1/workspaces/{workspace_id}/projects/{project_id}/board/openspec/tasks?change=add-greeting&archived=false`
requires access to both project features. Provide each of the two selectors
exactly once. Invalid queries return `400 validation_error`. A missing change
returns `404 openspec_change_not_found`. Disabled features return
`project_board_unavailable` or `openspec_unavailable` with HTTP 404. CLI
compatibility failures use the OpenSpec HTTP 409 Problems. Each item includes
`card_id`, current `title` and `column_id`, distinct `roles` and matching
`result_ids`. The same card appears once even if several selectors match.
A missing artifact on an identified change still counts. Uncertain change
identity is excluded. An unlinked eligible change returns `{"items":[]}`.

Agent tools manage links. The human Create and Finish schemas keep their
existing fields. Exact input removal review is exposed as `artifact_preview`
on the pending approval and `tool_approval.requested` event. The preview
contains the agent, project, card and revision, the displayed input, and the
removal reason. This preview is exclusive with `preview` and
`relation_preview`. Supply the matching `preview_id` and `allow_once` or
`deny` to the approval answer endpoint. Missing or mismatched IDs return
`400 validation_error`. Reusable grants return `409 tool_approval_ineligible`
and stale or interrupted reviews return `409 tool_approval_not_pending`.
An identical retry of an accepted decision returns the recorded resolution.
It includes the preview and `artifact_outcome` of `applied` or `denied`.
The terminal `tool_approval.resolved` event carries the preview under
`approval_request` and its specific `artifact_outcome`, including terminal
failures. Each effective mutation or reconciliation batch emits one durable
`board.updated`. Retries and no-ops emit none.
