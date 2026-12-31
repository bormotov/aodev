# Messages and session commands

## Message content and tool labels

- Messages have role-specific typed content parts. Reasoning and unknown parts are retained in history
  but stripped from inference prompts; only assistant messages carry reasoning and generation metadata.
  The coordinated `refine-message-model` change revises the existing v1 message shape once, on the
  stated assumption that there are no external v1 clients.

- Tool calls may carry a harness-resolved `label` for display, such as the winning Skill name for
  `load_skill`. The label is persisted with assistant messages, included in `tool.called` and
  `model.responded`, and never changes the call arguments or reaches model input. Older unlabeled
  `load_skill` calls are resolved from the session's current Skill context when history is read,
  without rewriting stored rows. Regular servers advertise `tool-call-labels`.

## Loaded Skill instructions

Each turn starts with Skill names, descriptions and origins. A successful
`load_skill` call makes that definition's instructions available to the
calling participant in later turns of the same session. The current eligible
body appears once in model context even after compaction or restart. The
transcript keeps the original tool result.

Each new turn checks Skill eligibility again. Edits apply at the next turn.
Detaching or excluding a Skill, or moving the session outside its scope, omits
its instructions. If the same definition becomes eligible again, its prior
load can apply again. A same-name definition from another scope needs its own
load. Branches inherit eligible loads within their captured history for the
corresponding member. Other members and sessions have separate loaded state.

A board Run that requests a Skill adds that request to the opening message.
The participant still has to load the Skill before its instructions can be
retained. Older results whose identity or ownership cannot be verified need
an explicit reload. Retained instructions count toward context size and stay
outside compaction summaries and saved memory.

## Viewer identity

- Viewer identity: `GET /v1/me` (operation id `getMe`) returns the current viewer as a participant.
  It rides the existing bearer flow rather than the public path list, so it answers `401` with a
  bearer challenge when authentication is enabled and returns the viewer when it is disabled. The
  same resolution backs `createTurn`, so the viewer and the user message it submits always report
  one implicit local human (`local-human`); that id is independent of token material, so rotating a
  credential never changes who a request is seen as. Turn input stays strict — a client-supplied
  `author` is rejected with `400 validation_error`, because the server owns author assignment.

## Session roles

- `POST /v1/sessions` accepts optional `session_role_ids` in both creation modes
  (by `agent_id` and the deprecated inline configuration). Servers that support it
  advertise `session-roles` alongside `agents` and `agent-roles`. The field is an
  array of active global role IDs and defaults to empty. Repeated IDs collapse in
  first occurrence order. `null`, a non-array or a malformed ID returns
  `400 validation_error`; an unknown role returns `404 role_not_found` and an
  archived role returns `409 role_archived`. A failed request creates no session.
- Every session representation from create, list, get and rename includes
  `agent_role_ids` for the agent's current global membership,
  `session_role_ids` for the stored assignment and
  `unavailable_session_role_ids` for the missing or archived subset. Collections
  are arrays, empty when nothing applies. The `agent` object keeps describing the
  agent's own configuration; session roles never modify it.
- Assignments are immutable. `PATCH /v1/sessions/{session_id}` with
  `session_role_ids` or `agent_role_ids` returns `400 validation_error`.
  Archiving a role keeps stored references: the ID remains in `session_role_ids`
  and is reported in `unavailable_session_role_ids` until the same role ID is
  restored. Branches and delegated sessions start with no session roles.

For example, with an agent that has no role and two active roles:

```json
POST /v1/sessions
{"agent_id": "agent-42", "session_role_ids": ["role-a", "role-b", "role-a"]}

201 Created
{
  "agent_role_ids": [],
  "session_role_ids": ["role-a", "role-b"],
  "unavailable_session_role_ids": []
}
```

## Authorship

- Message authors: every transcript message carries an immutable author identity — a `kind` and an
  opaque `id` — stored with the message in both session stores. The identity is transcript metadata
  and never becomes model input. The `authors` module in `aodev-core` owns the identities this
  implementation uses, so a live turn, a stored message and a message backfilled from legacy history
  describe the same producer identically; built-in tool registrations and the migration share one
  identity constructor. A tool result takes its identity from the registry entry that was actually
  invoked — fixed at registration from the source, instance and producer key, never from a name a
  provider reported — while error text the native executor synthesizes carries its own reserved
  identity.

## Repetition detection

- Streamed repetition detection: `[repetition_detection] min_fragment_length`
  (default 128, range 1-4096) and `[repetition_detection] repeat_count`
  (default 8, range 2-32) bound the exact-match detector that stops a generation
  repeating one fragment. `AODEV_REPETITION_DETECTION_MIN_FRAGMENT_LENGTH` and
  `AODEV_REPETITION_DETECTION_REPEAT_COUNT` override file values under normal
  precedence, and managed changes apply at restart. Servers whose store supports
  atomic interruption finalization advertise `stream-repetition-detection` and
  serve the reserved `/repeat` conformance fixture: the loop commits the partial
  message and the failed turn together, then publishes `model.interrupted`
  before `turn.failed` with reason `repetition_detected` and the turn agent as
  the failure source. The interrupted message keeps `finish_reason: interrupted`
  plus the structured interruption, including its originating turn id, in
  generation metadata; explicit `cancelTurn` still discards uncommitted partial
  text instead.

## Command templates and built-ins

- Chat command templates use OpenCode-style UTF-8 Markdown under `.opencode/commands/` in the
  session's project, workspace and managed data directory, and under `commands/` in configured
  built-in Skill roots. The legacy singular directory also works. Names come from relative file
  paths, including nested names such as `team/review`. Optional YAML frontmatter supplies
  `description`; the Markdown body supplies the prompt. Templates share the disk Skill trust
  policy and resolve live in project, workspace, global, then built-in order. The harness
  reserves `compact`, `search`, and `help`. Templates support `$ARGUMENTS`, quoted positional
  arguments (`$1`, `$2`, and so on), and appending arguments after a blank line when the
  template has no placeholders. The highest position takes the remaining arguments. Shell
  blocks and attachment markers stay text.
- The internal chat command service accepts text and structured invocations. A doubled leading
  slash escapes the command prefix. `help` lists effective commands and `search` uses the existing
  memory search with session context and caller authorization. Both return harness events.

## Compaction

- Explicit `compact` runs without inference. It deterministically summarizes older committed
  user and assistant text, retains the last two complete exchanges, redacts the summary, and
  publishes only when the projected prompt is smaller. A project session writes the summary to
  project memory and a projectless session to system memory, using normal provenance, redaction
  and exact-text deduplication; activity already covered by a lifecycle save is skipped. The
  compact event reports the boundary, size and memory disposition. Original messages and their
  IDs remain in the transcript; later turns use the summary followed by the retained suffix.

## Session membership and attribution

- Every session has exactly one `user` and one `agent` membership, created with it and returned as
  `session_participants`. Membership IDs are opaque, stable for the session's lifetime and confer no
  permissions. The agent membership references the stored agent (`agent_id`) and owns the chat's
  role selection (`session_role_ids`, with session-roles); the user membership represents the local
  human. The existing author-derived `participants` list is unchanged and may include tools.
- Messages, output tool calls and participant-produced turn and session events carry an optional
  `participant_id` naming the responsible membership. It is omitted for system, automated and
  cross-session input, memory recall, project broadcasts and delegation records. It never replaces
  `author`, `tool_author` or `source`: a tool result keeps its executor author while the invoking
  agent is the responsible member.
- Branches project inherited references into the reading branch's own memberships; source history is
  never rewritten. Entries without a matching member stay unassigned.
- Client input stays strict: `session_participants` is rejected in session creation and patch bodies,
  and `participant_id` and `turn_id` in turn input.

### Multi-agent chats

- Servers advertising `multi-agent-chats` accept `agent_participants` when creating a session. The
  array contains one to four ordered memberships, each with an active `agent_id`, a distinct
  trimmed `display_name`, and optional membership-specific `session_role_ids`. The same agent may
  appear more than once. Existing `agent_id` creation remains the single-agent request.
- Group input accepts optional `recipient_ids`, which are membership IDs in creation order. Omission
  uses the last accepted selection, initially all agent memberships. The server stores one user
  message and schedules selected turns serially; each turn keeps its own participant and settings
  snapshot. A rejected submission does not change the remembered selection.
- While any group answer is running or waiting, new user input returns `409 answers_pending` and
  leaves the transcript and selection unchanged. Approval answers and turn cancellation remain
  available. `POST /v1/sessions/{session_id}/turns/{turn_id}/cancel` stops only that turn and
  advances to the next selected participant. `POST
  /v1/sessions/{session_id}/messages/{message_id}/cancel` stops all work for that message, retaining
  any streamed visible partial answer once with a cancelled status and cancelling queued turns
  before they start. Repeating the request is safe.
- Session reads expose the next `recipient_ids`, the active turn separately, and queued or cancelled
  participant outcomes. After restart, the server closes interrupted group work and queued turns
  before restoring single-agent input waits; completed answers remain in history.
- System-originated input is accepted through the internal runner delivery entry point with a stable
  delivery ID and source author. Delivery is durable and idempotent per session. It waits behind
  group generation and approval or structured-input waits, then runs with the last accepted recipient
  selection. Cross-session delegation results keep their existing ordered durable delivery queue and
  are admitted after the group reservation closes. Neither source changes the remembered selection.

### Group mentions

- Servers advertising `group-chat-mentions` require mentionable names when creating a multi-member
  `agent_participants` group. `mentions_enabled` is derived from the saved roster. It is true when
  the group has at least two members whose trimmed display names start with a Unicode letter
  or decimal digit and contain only letters, decimal digits, combining marks, underscores or hyphens.
  Folded names `user` and `all` are reserved. Existing groups with other names remain usable with
  mention parsing disabled; single-agent sessions stay unchanged.
- Group instructions are injected for every multi-agent chat. They include the ordered roster and
  stable labels captured when the chat was created, and remind each participant to answer only as
  itself, use tools only for the current request, and respect the current recipient permissions.
  Current grants are checked independently for every turn. Eligible sessions also receive the
  mention syntax; older incompatible groups receive the same group conduct rules without mention
  syntax.
- An eligible session reports `mentions_enabled`. On ordinary sends, add `group_mentions: true` to
  either `/v1/sessions/{session_id}/turns` or `/v2/sessions/{session_id}/turns` to recognize complete
  `@name` tokens in each text part. Recognized names select recipients for that message only and
  leave the saved selection unchanged. If no agent name is recognized, the valid `recipient_ids`
  selection or remembered default applies. Unknown names stay literal, so a typo beside a known
  mention still leaves the typo in the shared request:

  ```json
  {"text": "@Reviewer please check this, @Reviever", "group_mentions": true}
  ```

- Omitting the flag or setting it to false treats every `@name` as ordinary text and follows normal
  recipient selection. The user cannot summon an agent with `@user`; agent references in replies are
  informational only. A visible assistant `@user` marks that reply as needing the user's attention.
  Mention completion and highlighting use the saved roster and are available only while
  `mentions_enabled` is true. Unknown tokens stay plain text, including across streamed updates.
  User messages expose `addressed_participant_ids` and `mentions_applied`; assistant messages expose
  `needs_user_attention` when supported. These fields survive reload, while older messages without
  mention metadata remain unmarked.

## Chat settings, participant context, and turns

The title, project, panel, lineage, and transcript belong to the chat. A
compaction checkpoint belongs to the acting membership in that chat. The agent
uses its checkpoint and retained transcript suffix for generation. A branch
starts with its own checkpoint for the inherited prefix.

The acting membership also owns accumulated provider token counts and the
latest projected history size in bytes. A completed tool-producing model step
can contribute usage before the turn finishes. Unreported counts remain
unknown. Resuming a wait adds newly completed steps once. Reusable local model
sessions are scoped by chat and membership.

An admitted turn records the acting membership, backend, effective model when
known, and resolved roles internally. Later configuration edits do not change
that record. For example, a person's input, an assistant's tool call, and the
executor's tool result may all carry `turn_id: "turn-17"` while keeping their
own authors and participant references. A branch keeps the original link on
inherited messages and assigns its own turn ID to newly produced output.
History with no recorded link omits the field.

## Ideas runs

When a card launches an Ideas run, the user message retains the card description.
The session shows progress for proposal, grouping, scoring and publication.
Proposals, grouping replies and ballots remain outside the chat transcript and
turn event streams. Model calls receive a fresh context for each phase.
Grouping sees anonymous proposal copies. Scoring sees the brief, any attached
result and only the options the voter did not author. Text and writing style
can still reveal who wrote a proposal.

The session stays busy until publication or termination. Stop cancels work
for the initiating message, including future phases. A restart interrupts
unfinished runs and releases the session for ordinary input. If every
proposal fails, the run ends without a result. Otherwise the final document
can include warnings and unscored options.

Completed documents remain on the project board after the source chat is
deleted. An explicit attachment snapshots the selected result for a later
run in the same project. Disabling the board suspends access to the documents.
Deleting the project removes them.
