# SQLite migrations and recovery

The session and memory databases have independent version histories.
See [storage rules](../py/packages/store/AGENTS.md) for migration requirements.

## Rollback

Stop the service before restoring the verified `<database>.bak-<version>` for the
**original** schema version with matching older code. For a single step to version N
use the backup for N−1. For example, use `<database>.bak-29` for 29 → 30.
Restoring discards later writes in the restored database, including session, project,
board and OpenSpec event changes. It leaves other stores and filesystem effects in place.

- Session rollback leaves memory entries and save receipts in the separate memory database.
- Confirmed workspace Skill packages remain discoverable after rolling back version 11.
- Change plan filesystem effects survive rollback of version 19.
- Integration API keys are write-only and encrypted using the private
  `<database>.integration-key` file. Keep this file protected and back it up separately.
  If it becomes unreadable, restore the matching file or clear affected credentials
  and re-enter them through the integration API.

## Memory database

Memory database schema versions 2 and 3 add nullable workspace, project and user
provenance and durable save coverage receipts. A lifecycle pass records coverage only
after a successful memory mutation, for the activity it actually offered; a pass with no
write or one that times out records nothing. Explicit compaction commits its summary
entry and receipts together and reuses matching receipts on retry.

Memory database schema version 4 adds nullable `source_turn_id`, `source_backend_id`,
`source_model` and `source_method` creation provenance columns. Existing rows keep their
original scope, text, metadata, IDs, timestamps and recorded provenance; the new columns
are not backfilled and read as null on the wire. New stored entries record their entry
point method (`tool`, `automatic`, `compaction` or `api`) and, when available at creation,
the originating turn, generating backend and reported or requested model. Upgrading from
version 3 writes and verifies `<memory-db>.bak-3` before applying the additive columns.

To roll back, stop the service and restore the verified `<memory-db>.bak-3` with matching
older code. Restoring discards writes made after the upgrade. Upgrades from version 2 or 1
use the original-version backup (`.bak-2` or `.bak-1`); if an upgrade crossed several
versions, restore the backup for the schema version you are returning to.

## Session database versions 4–11

| Version | Changes and upgrade behaviour |
|---|---|
| 4 | SQLite schema version 4 added the author column and backfills existing rows in the same upgrade transaction that converts legacy content. The backfill is an approximation: user messages identify the implicit local human, assistant messages identify the session's stored agent when one is recoverable, and a tool result identifies the tool named in the nearest preceding matching assistant call under the built-in source. History that supports no such answer keeps its data and carries a reserved `unknown` identity naming its legacy source category. When the first real owner replaces the implicit local human, the history authored by `local-human` is reassigned to that owner. |
| 5 | Turn failure sources: SQLite schema version 5 adds nullable producer kind and id to turns. Finalization writes the source with the failed status. Existing turns and restart failures have no recorded source. |
| 6 | Agent records: SQLite schema version 6 adds persistent agents and immutable session references. The migration seeds each recoverable agent from its earliest usable snapshot and preserves every session's own configuration, messages and turns. History with no recoverable agent uses an internal recovery reference. A legacy snapshot without a model keeps using the backend default. |
| 7 | Skills: SQLite schema version 7 adds reusable Markdown instruction records and agent attachments. Sessions resolve current Skill values from the referenced agent. Skill edits and detachment apply to existing sessions on their next turn. |
| 8 | Session configuration: SQLite schema version 8 removes the copied agent configuration from sessions; the durable agent record is the source of truth. The migration preserves session history, message authors and legacy list-filter IDs. |
| 9 | Disk Skill attachments: SQLite schema version 9 adds an optional agent workspace binding and ordered named Skill attachments. Existing agents migrate with no workspace binding and no named attachments; managed Skill links, sessions and history are preserved. |
| 10 | Qualified Skill attachments: SQLite schema version 10 persists one ordered list with managed foreign keys and scoped disk paths. Existing name selectors and managed links retain their lookup behavior and ordering. |
| 11 | SQLite schema version 11 adds imported Skill text and provenance. |

## Session database versions 12–19

| Version | Changes and upgrade behaviour |
|---|---|
| 12 | Projects: SQLite schema version 12 adds workspace-owned project records and nullable session project references. Existing sessions keep their agent references, history, and turns and have no project. |
| 13 | Project Skill compatibility: SQLite schema version 13 adds one optional unique legacy catalog scope alias to each project. Existing projects have no alias until a matching configured project root is linked during regular server startup. |
| 14 | Integrations: SQLite schema version 14 adds integration settings with managed Skill references. Agent configurations preserve an ordered integration selection. Upgraded agents start with no integration selections. |
| 15 | SQLite schema version 15 tracks the latest offered session activity. |
| 16 | User-input continuations: SQLite schema version 16 adds durable pending and ready user-input continuations keyed by their turn. Existing sessions, messages and turns are unchanged. |
| 17 | User-input resolution records: SQLite schema version 17 adds compact per-session resolution identity (request, turn, bound viewer, outcome) written atomically with an answer, dismissal or cancellation, plus a per-turn event sequence high-water mark for recoverable replay. Ready checkpoints from the prior version seed their resolution identity during the upgrade; resolutions whose checkpoints were consumed before upgrade have no public request history. |
| 18 | Registered workspaces, change plans, approvals and item outcomes. |
| 19 | Change plan storage: session schema version 19 adds lifecycle state, reviewer-scoped review queries and durable session notifications for submission, application and decline. The migration derives state from existing approval and item records. |

## Session database versions 20–30

| Version | Changes and upgrade behaviour |
|---|---|
| 20 | Chat command history: session schema version 20 adds structured system-action events with their own stable identities and ordering. Session history reads require session access and check the result's resource permissions. Deleting a session deletes its command events. |
| 21 | Session schema version 21 adds the compaction checkpoint and its reservation. |
| 22 | Session schema version 22 adds durable command invocations and shared session event ordering. Existing command results, message IDs, and change-plan replay IDs are retained. |
| 23 | Session schema version 23 adds template command display metadata to the invocation linked to its user message. Authorized message history includes the original command line and display annotations when available. |
| 24 | Session schema version 24 adds internal completion diagnostics. The session database records counts of empty text and reasoning chunks and available token counts per affected completion. Session deletion removes its diagnostics. |
| 25 | Session schema version 25 adds project-owned Kanban boards, including for directoryless projects. New and upgraded projects start disabled. Disabling preserves columns and cards, and successful project deletion removes the board. |
| 26 | Session schema version 26 adds the session panel's stored open flag and nullable tab, and durable `project_board_events` sharing the session event sequence. New and upgraded sessions start closed with no tab, and closing keeps the selected tab. Every successful board mutation records one project-scoped event in its transaction; rejected mutations record none. |
| 27 | Session schema version 27 adds each project's durable OpenSpec opt-in with a disabled default for new and upgraded projects, and `project_openspec_events` on the shared session event sequence. The flag changes and the project-scoped event commit together; observed changes record one event each. |
| 28 | Session schema version 28 adds immutable branch ancestry with fixed message and command boundaries, operation receipts and pending text dispatches. Existing sessions remain roots. Structured-input checkpoints retain queued calls and the original step budget. |
| 29 | Session schema version 29 adds durable delegated assignments, ordered parent result envelopes, pending dispatches, and delegation metadata on agent-authored inputs. Existing sessions have no assignments and existing agents default to an empty executor list. |
| 30 | Session schema version 30 adds completion ordering and message placement for backend failures. Existing failures keep their original turn data and use the visible input as a placement fallback. |

## Session database version 31

Version 31 adds global roles, a nullable role reference and sparse settings
to each agent. The schema upgrade saves a verified backup of the original
database and marks the existing agents for conversion. On startup the server
compares both active and archived agents with the release catalog for their
stored workspace binding. It keeps exclusions, unresolved references and
selection order, carries forward explicit memory-saving choices and leaves
role membership empty. Conversion writes the overrides and clears the
corresponding markers atomically. A failed catalog read rolls back conversion,
so a later startup can retry using the saved legacy selections. Once converted,
an agent's saved pins survive restarts and subsequent changes to defaults.

To revert a deployment upgraded from version 30, stop the server and restore
the verified `<database>.bak-30` with the matching older binary. Use the original
version's backup if the upgrade crossed multiple schema versions. Reconcile
sessions, roles, assignments and other writes created since the backup before
reverting. The session backup leaves the separate memory database in place.

## Session database version 32

Version 32 preserves saved proposal grants and denials on agents with layered
settings by recording them as explicit agent overrides. Other agents retain their
legacy setting until they adopt layered settings. A missing grant continues
to resolve to false unless inherited from a role. Stored capability ceilings
remain in force. To revert an upgrade from version 31, stop the server and
restore the verified `<database>.bak-31` with the matching older binary.

The same upgrade adds immutable configuration-plan reviews and internal
revision records to the existing change-plan lifecycle. Existing plans keep
their creation-only format and history. The two plan families use the same
reviewer-bound session event sequence.

## Session database version 33

Version 33 extends the change-plan journal with the `updated` outcome. Existing
entries retain their keys, ordering and contents. Database edits and their
terminal outcomes commit together. Managed configuration publication records
recovery hashes before writing the managed file. Recovery preserves later edits
when the file no longer matches the recorded revision.

To revert from version 33, stop the server and restore the verified
`<database>.bak-32` with the matching older binary. If an upgrade crossed several
versions, use the original-version backup. The database backup does not restore
managed configuration files or workspace directories. Review those separately
before reverting them. Disable new submissions and finish or decline pending
plans before downgrading where possible.


## Session database version 34

The migration combines the former effective `memory_read` and `memory_search`
values with logical OR. Both were enabled in the previous release defaults.
It resolves roles against those defaults and agents against their former
roles before replacing the keys. A layer that pinned either key pins the
combined value. A layer with neither pin continues to inherit. This includes
archived roles and agents.

Ordered selections replace the first occurrence of either key with
`memory_read` and remove later occurrences. An empty selection still denies
all four permissions. Pre-role selections use the existing difference
migration against the consolidated defaults.

To revert an upgrade from version 33, stop the server and restore
`<session-db>.bak-33` with the matching older binary. Use the backup for the
original schema when skipping versions. The merged value cannot reconstruct
the previous pair of settings.

## Session database version 35

Version 35 introduces MCP configuration, encrypted credential bindings,
managed Skill references and complete catalog snapshots. The native settings
and existing agent and role selections retain their original values. Deleted
MCP identities are retained as retired identifiers so a concurrent selection
cannot commit a reference to a removed connection. No executable is launched
by the migration.

To roll back an upgrade from version 34, stop the server, drain MCP processes
and revoke grants. Restore the verified `<session-db>.bak-34` with the
matching binary. Preserve the upgraded database together with the credential
key file if MCP records will be recovered later. The database backup and key
file together are sensitive. Reconcile any later agent, role and session
writes before reverting.

## Session database version 36

Version 36 adds `session_roles`, an ordered child table of session-to-role
references keyed by session and role with a unique position per session.
Session deletion cascades; role rows are never deleted by this table, so a
reference keeps its identity through role archival and restoration. Existing
sessions acquire no rows and keep their agent references, metadata, messages
and turns; the upgrade copies no role contents or global membership. Creation
validates the deduplicated selection as active roles under the same write
transaction that stores the session, so a concurrent archival either commits
first (creation fails with `role_archived`) or waits for creation.

To roll back an upgrade from version 35, stop the server and restore the
verified `<session-db>.bak-35` with the matching older binary. Use the backup
for the original schema when skipping versions. Restoring discards session
role assignments created later, but leaves roles, agents and the separate
memory database in place. Reconcile later writes before reverting.

## Session database version 37

Version 37 adds fixed session membership. Each session gets exactly one `user`
and one `agent` row in `session_participants`; the agent row references the
session's stored agent and the pair carries unique opaque IDs. The ordered role
selection moves from `session_roles` to `session_participant_roles`, owned by
the agent participant, in the same positions. Existing unavailable role
references move without revalidation. The migration verifies that every
session has both memberships, that each agent membership references its stored
agent and that the ordered role rows match the old ownership table before it
retires that table. A failed check aborts the upgrade transaction.

The same version adds nullable `participant_id` references to messages,
command invocations and change-plan events. History is backfilled only where
responsibility is unambiguous: confirmed local human input identifies the user
participant, assistant output whose author is the session agent identifies the
agent participant, and a tool result identifies the invoking agent only when
exactly one earlier call carries its call ID. Unknown authors, ambiguous or
orphan call links, delegated input and automated notices stay unassigned. Tool
calls stored on attributed assistant messages receive the same reference.
Command invocations inherit the reference of their linked user message, and
change-plan events identify the proposing agent on submission and the reviewer
on a decision. Authors, content, ordering, IDs, boundaries, call linkage,
delegation metadata and retained events are otherwise unchanged.

To roll back an upgrade from version 36, stop the server and restore the
verified `<session-db>.bak-36` with the matching older binary. Use the backup
for the original schema when skipping versions. Restoring discards memberships,
attribution and any later session writes, but leaves agents, roles and the
separate memory database in place. Reconcile later writes before reverting.
Branches project inherited attribution into the reading branch's membership at
read time; source rows are never rewritten.

## Session database version 38

Version 38 assigns each saved compaction summary and boundary to the session's
agent membership. The upgrade checks membership ownership before committing.
Usage and context size start unknown. Existing turns and pending input
continuations retain their IDs and state. The new execution snapshot and message
link columns start empty. History keeps its original order, authors and
interruption references.

To roll back an upgrade from version 37, stop the server and all CLI runs using
the database. Restore the verified `<session-db>.bak-37` with matching older code.
Use the original schema's backup after a multi-version upgrade. Reconcile session
writes made after the backup. The separate memory database remains in place.

## Session database version 39

Version 39 adds `tool_approvals`, keyed by session, fixed participant membership
and canonical tool identity, and `tool_approval_requests`, bound to a session,
participant, turn and tool call. The approval table contains active records only;
revocation deletes the active record, while earlier assistant messages retain the
approval ID on the attributed tool call. Existing sessions and call history are
unchanged and start with no reusable approvals or pending requests. Session
deletion cascades both tables; branches and delegated sessions do not copy them.
Pending requests for turns interrupted by server restart are marked expired
before the API accepts answers.

To roll back an upgrade from version 38, stop the server and restore the verified
`<session-db>.bak-38` with matching older code. Use the backup for the original
schema when skipping versions. Reconcile session writes made after the backup;
the separate memory database remains in place.

## Session database version 40

Version 40 widens `session_participants` to allow one user and up to four
ordered agent memberships. It removes the one-agent-per-session uniqueness
constraint and adds a nullable session-local `display_name`, with a unique
case-insensitive index for named memberships. Existing memberships retain
their IDs, owner, position, agent reference and role selections; their names
remain null. Messages, commands, plans, participant state, model-step records
and approval records keep their membership references. The migration verifies
foreign keys and rolls back as one transaction on any failure.

To roll back an upgrade from version 39, stop the server and restore the
verified `<session-db>.bak-39` with matching version 39 code. Use the backup
for the original version when the upgrade crossed several schemas. Restoring
discards groups and all later session writes; agents, roles and the separate
memory database remain in place. Reconcile later writes before reverting.

## Session database version 41

Version 41 records the last accepted ordered recipient selection on each
session and adds an ordered queue linking one user message to its participant
turns. Existing sessions have an empty stored selection and read as selecting
their sole agent membership. Admission stores the shared input, first running
turn, selected recipients and undispatched turns in one transaction. Queued
turns have participant identity but no start time or execution snapshot.
Stop all keeps cancelled queued outcomes and any visible partial answer while
closing pending tool approvals and structured-input waits. Terminal handoff
marks the next queued turn running in the same transaction that finishes the
current turn.

To roll back an upgrade from version 40, stop the server and restore the
verified `<session-db>.bak-40` with matching version 40 code. Use the backup
for the original version when the upgrade crossed several schemas. Restoring
discards recipient selections and queued work along with later session writes;
reconcile active group work before reverting.

## Session database version 42

Version 42 adds an ordered durable inbox for system-originated session input.
Each delivery is unique within its session, preserves its source identity and
receipt order, and remains pending across restart until the runner admits it.
Existing sessions have no inbox records. To roll back from version 42, stop the
server and restore the verified `<session-db>.bak-41` with matching version 41
code; reconcile deliveries accepted after that backup before reverting.

## Session database version 43

Version 43 snapshots each named agent membership's initial active role labels in
membership order. Existing membership names and IDs are unchanged. It adds
nullable group mention provenance to messages: ordered effective recipient
membership IDs and whether parsing was applied to user inputs, plus a user-
attention flag for assistant messages. Existing rows remain null and do not
acquire retroactive mention or attention state. To roll back from version
43, stop the server and restore the verified `<session-db>.bak-42` with matching
version 42 code; reconcile later session writes before reverting.

## Session database version 44

Version 44 adds current and original creation task types to project board cards,
backfilling both values to `task`. The original value preserves creation retry
comparison after a card is reclassified. It also adds indexed per-card run
history with the launch identifier, request digest, task type, session and turn
references, and creation time. Existing cards have no synthesized run records.
Session references are intentionally not foreign keys so deleting a session
leaves history that can be shown as unavailable. Deleting a project cascades
through its cards and run history. Disabled boards and their records are
preserved. To roll back from version 44, stop the server and restore the
verified `<session-db>.bak-43` with matching version 43 code; this discards
board type changes and launches written after the backup.

## Session database version 45

Version 45 rebuilds the board card and run tables to admit the `ideas` task
type while preserving every existing card, run, creation type, history digest,
index and foreign key. Existing runs keep a null scenario limit and no
scenario status. It adds normalized proposal-limit and project-result input
snapshot fields, durable Ideas phase and progress fields, a private phase
response table, and immutable project result documents. Session IDs on result
documents are attribution only and have no foreign key, so source chat deletion
does not remove a published result. Project deletion cascades through run
inputs, private work and results; disabling a board preserves all of them.
Terminal cleanup removes private phase responses, while result documents remain.

To roll back from version 45, stop the server and restore the verified
`<session-db>.bak-44` with matching version 44 code. Restoring discards Ideas
runs, attached result snapshots and published documents created after that
backup. Reconcile those later writes before reverting.


## Session database version 46

Version 46 adds `mcp_integrations.call_timeout_seconds`, a required integer from
1 through 86400. Existing connections receive 330 seconds. Their revision,
idle interval, credentials, cached tools and attached Skill are preserved.
The migration uses the ordered session database upgrade and its verified
backup of the original version.

To roll back, stop the server and restore the verified `<database>.bak-45`
alongside the matching version-45 code, or use the corresponding original
version backup and code if the upgrade began earlier. Keep the credential
key for that database. Settings edits after the backup, including execution
timeout overrides, are absent from the restored database.

## Session database version 47

Version 47 rebuilds the board card and run tables to add Review and its phases.
The migration preserves card creation types, run digests, input snapshots,
indexes, foreign keys, disabled boards and published Ideas documents. Existing
runs acquire no Review state. New reviews store membership snapshots, the
current draft and phase data, and blocker decisions in project-owned tables.
Project deletion cascades through these records. Published results and run
history survive source chat deletion.

To roll back, stop the server and restore the verified `<session-db>.bak-46`
with matching version 46 code. For upgrades from an earlier version, restore its
original-version backup and matching code. Later Review launches, decisions,
published documents and other session changes are absent from the restored database.

## Session database version 48

Version 48 widens Board card and launch types and scenario phase checks for
Debate. It preserves the IDs, launch digests, reference snapshots, history
and results for Ideas and Review, including runs whose chats were deleted.
Board enablement and existing Review threads and decisions are copied through
with their original references. Debate snapshots and continuation receipts
start empty. The migration checks foreign keys before commit.

Before downgrading, disable Debate launches and cancel any active Debate
runs, including those waiting for Continue. To return to version 47, stop
the service and restore the verified `<session-db>.bak-47` with matching code.
Use the original-version backup when skipping versions. Preserve the upgraded
database if you need its later Board results or session writes.

## Session database version 49

Version 49 gives existing cards revision 1 and records their stored title
and nullable description as creation inputs. It preserves the original
creation type, even for cards whose current type differs. Review records
start empty and follow the retention of their owning session and approval
request. The migration keeps the separate memory database untouched.

The migration verifies the WAL-consistent backup of the original schema before
writing. To roll back from a version 48 upgrade, stop the server and restore
the verified `<session-db>.bak-48` with matching version 48 code. If the
upgrade skipped versions, restore the backup and code for the starting version.
The restored database excludes later card edits, approvals, launches and
other session database writes.

## Session database version 50

Version 50 reserves project, session and card identities, including deleted
sessions still referenced by board runs. It assigns new canonical IDs to every
card in a duplicate-ID set and keeps each original project-qualified address as
an alias. The unqualified ambiguous ID stays reserved. Other card IDs are
preserved. The upgrade rewrites owning references in run, result and review
tables together and retains historical snapshots and receipt inputs.

Each existing run contributes one origin event using its recorded time. Its
input message is linked if it still exists. Moved chats retain their original
card owners, and deleted chats retain an unavailable historical entry. Earlier
agent actions have no reliable provenance. Existing titles are preserved.
An empty title with no known association remains eligible for first-link naming
because old records cannot distinguish an untouched title from a manual clear.

The ordered upgrade verifies a WAL-consistent backup of the starting schema
and checks foreign keys before committing. To roll back a version 49 upgrade,
stop the service and restore the verified `<session-db>.bak-49` with matching
code. For an upgrade from an earlier schema, restore its original-version
backup and matching code. Restoring discards subsequent session database
writes and leaves the separate memory database and external effects in place.

## Session database version 51

Version 51 makes the board card the direct owner of every saved result. It
retains launch and historical session IDs, even when a chat has moved or been
deleted. The migration takes ownership from the relational keys, including
any canonical card IDs assigned in version 50. It takes the result kind from
the saved document and records untagged Ideas internally as Ideas. Author and
summary start empty. Result IDs, timestamps, document JSON and previously
captured launch inputs are copied without changes.

The ordered migration verifies a WAL-consistent backup of the starting
schema and checks foreign keys before committing. An unexpected document
kind or broken reference aborts the upgrade. To roll back from version 51,
stop the service and restore the verified `<session-db>.bak-50` with matching
version 50 code. When upgrading from an earlier schema, restore the backup
and code for that starting version. Restoring discards later session database
writes. The separate memory database and external effects remain in place.

## Session database version 52

Version 52 adds active workers and replay receipts to the project board.
Each worker holds its admission brief, the last result sequence visible at
admission and any session, turn or launch references. Historical result rows
receive a per-card sequence ordered by their original timestamp and ID.
Existing documents retain their IDs, bytes and attachment snapshots.
Existing result summaries and authors remain as stored.

The migration preserves takers, session links, titles, aliases and columns.
Confirmed running scenarios receive a source-bound worker and move their card
to In progress. On startup the service settles each interrupted scenario
once with a failed summary and clears its active worker. An existing
In progress card with no confirmed worker stays In progress and is stalled.

To roll back a 51 → 52 upgrade, stop the service and restore the verified
`<database>.bak-51` with version 51 code. An upgrade crossing more than one
version uses the backup for the original version. Restoration discards
subsequent session database writes. The separate memory database and
external filesystem effects remain in place.

## Session database version 53

Version 53 adds task relations and one-use relation review receipts. The
relation indexes cover both card directions and unresolved worker provenance.
Origin session and message identifiers are retained as historical attribution
when a chat is moved or deleted. Old cards start with an empty relation
graph, and old creation receipts replay as requests with an empty initial
relation list. Active workers keep the direct references captured at start,
and older workers start with an empty snapshot. Card fields, active workers,
result content, pending card edits, launches, session links and existing
receipts retain their values.

The upgrade creates and verifies a WAL-consistent backup of the starting
schema before advancing the version. To roll back a 52 → 53 upgrade, stop
the service and restore the verified `<database>.bak-52` with version 52
code. An upgrade crossing multiple versions uses the original-version backup
and corresponding code. Restoration discards later writes to the session
database. The memory database and external filesystem effects remain in place.

## Session database version 54

Version 54 stores the optional requested Skill reference and launch-time
display name on each board run. Both fields start empty on existing runs.
Older launch receipts replay with the same request fingerprints. The upgrade
does not infer selections from transcripts. Card result history matches records
to their original run using the project, card, launch, session and worker
identities. A Skill rename or removal does not change those records.

The migration verifies a WAL-consistent backup of the starting schema before
writing. To roll back a 53 → 54 upgrade, stop the server and restore the
verified `<database>.bak-53` with matching version 53 code. For an upgrade
crossing multiple versions, restore the original-version backup and matching
code. Restoration discards subsequent session database writes. The separate
memory database is unaffected.

## Session database version 55

Version 55 adds a nullable private Skill identity to tool result messages.
The identity commits with a successful built-in Skill load. Existing rows
start with no recorded identity. Original messages, participant and turn
links, branch boundaries and compaction checkpoints keep their stored values.

For a 54 → 55 rollback, stop the server and restore the verified
`<database>.bak-54` with version 54 code. If the upgrade crossed multiple
versions, use the original-version backup and matching code. Restoration
discards later session database writes. The memory database is unaffected.

## Session database version 56

Version 56 adds project-scoped OpenSpec associations for board inputs and
result outputs, together with attachment call receipts. Existing cards,
results and work snapshots start with empty artifact collections. Existing
creation and Finish requests keep their original fingerprints when the
artifact list is absent or empty. Pending approvals and scenario documents
retain their stored values.

The migration uses the verified WAL-consistent backup of the starting schema.
For a 55 → 56 rollback, stop the server and restore the verified
`<database>.bak-55` with version 55 code. An upgrade across multiple versions
uses the backup and code for the original version. Restoring it discards
subsequent session database writes. OpenSpec files and the separate memory
database are unaffected.

## Session database version 57

Version 57 stores one-use artifact removal previews and outcomes with their
tool approval requests. Existing approvals keep their original review types
and decisions. Running workers gain a field for fixed artifact references.
Existing workers and older admission receipts have empty artifact snapshots.

For a 56 → 57 rollback, stop the server and restore the verified
`<database>.bak-56` with version 56 code. Restoring the backup discards later
session database writes. The OpenSpec tree and memory database are unaffected.
