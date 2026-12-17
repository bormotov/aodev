# memory Specification

## Purpose

Defines how sessions label entries in shared memory and how those labels influence recall.

## Requirements

### Requirement: Memory entries carry the creating session's project

Each entry SHALL have one scope of system, workspace, project, agent, or user. A non-system scope SHALL carry its binding ID. By default, new session-originated entries SHALL use project scope with the session's stored project ID when present and system scope otherwise. An agent memory add with an explicit scope level SHALL follow the agent memory add rules. New entries created outside a session SHALL use system scope.

#### Scenario: A project session creates an entry

- **WHEN** a memory write targets a session associated with a project and uses the default scope
- **THEN** the scope carries that session's stored project ID, including when the project has no usable directory

#### Scenario: A projectless write or legacy entry

- **WHEN** a projectless session creates an entry with the default scope or an upgrade encounters a recognized legacy entry without a project label
- **THEN** it is available at system scope and its content is preserved
### Requirement: Project scope includes the session's project and global matches

Relevant mode SHALL include system entries and matching workspace, project, agent, or user entries. Workspace and project eligibility SHALL follow the context's workspace and project IDs. Agent and user bindings SHALL match independently of each other and of the workspace and project. An absent ID SHALL match no binding of its kind. Relevant search SHALL preserve full-text match order among eligible entries, then apply the limit.

#### Scenario: Eligible matches fill the requested limit

- **WHEN** relevant search finds matches bound to the context project, its workspace, the current agent or user, the system, and an unrelated project
- **THEN** the unrelated project is excluded before applying the result limit

#### Scenario: An agent or user matches independently

- **WHEN** a matching agent entry or matching user entry was created in a different project or workspace
- **THEN** it is eligible through its own binding

### Requirement: All-memory scope prioritizes the session's project

All-memory mode SHALL consider matches across the store. Search SHALL rank the context's project matches first, then matches explicitly bound to the context's workspace, agent, or user, then the remaining matches, including system entries. Search SHALL preserve full-text match order within each group, use a stable tie-break, and apply the limit after ranking.

#### Scenario: Project matches outrank other matches

- **WHEN** an all-memory search finds a weaker current-project match and stronger current-workspace, system, and other-project matches
- **THEN** the current-project match comes first, followed by the current-workspace match
- **AND** the system and other-project matches retain their relative full-text order and can fill remaining slots

### Requirement: Memory exposes an asynchronous backend-independent contract

Internal callers SHALL use asynchronous add, get, search, update, delete, and list operations at the shared harness boundary. IDs and cursors SHALL be opaque. Entries SHALL contain plain text, creation and update timestamps, a scope, creation provenance with optional IDs, and free-form JSON object metadata. Provenance SHALL remain independent of scope.

#### Scenario: An entry is saved and retrieved

- **WHEN** a caller adds an entry with text and metadata in resolved runtime context
- **THEN** the service returns an opaque ID, harness-assigned timestamps, scope, and provenance, and get returns the stored values

#### Scenario: An entry is updated

- **WHEN** a caller updates a live entry's text or metadata
- **THEN** subsequent reads reflect the changes and retain its ID, creation timestamp, scope, and provenance
- **AND** the harness sets the update timestamp

### Requirement: The harness redacts secrets in memory writes

The shared harness write boundary SHALL scan supplied entry text on every add and text update, including agent tools, lifecycle saves and HTTP writes. It SHALL replace recognized secrets with deterministic placeholders identifying their kind before text reaches persistence or indexing. It SHALL preserve text outside the matched spans. Metadata-only updates and reads SHALL leave existing text as stored.

#### Scenario: A write contains multiple secrets

- **WHEN** an add or update supplies text containing recognized secrets of several kinds
- **THEN** persisted text contains typed placeholders for each secret and preserves the surrounding text
- **AND** full-text indexing uses the sanitized text and a subsequent read returns that text

#### Scenario: A lifecycle save invokes a write tool

- **WHEN** the lifecycle save pass submits recognized secret text through an authorized memory tool
- **THEN** the tool uses the same redaction and reporting behavior as an ordinary turn

#### Scenario: Metadata-only update of a historical entry

- **WHEN** a client changes only the metadata of an entry that predates redaction
- **THEN** the existing text is retained and the write reports no text redaction

### Requirement: Memory redaction uses declarative rules

The harness SHALL load detection rules from data that can be extended without detector code changes. The default catalog SHALL cover common key and token formats, multiline private key blocks, credentials in URLs and connection strings, and password assignments. If the detector cannot safely process a supplied text, the harness SHALL fail the write with a safe error before storing it.

#### Scenario: A rule is added to the catalog

- **WHEN** a valid rule using the supported rule format is added and loaded
- **THEN** writes recognize that rule's matches and report its kind without changing detector code

#### Scenario: Sanitization is unavailable

- **WHEN** a text write cannot be safely processed by the detector
- **THEN** no entry is created or changed and the write error omits the supplied text and matched values

#### Scenario: Clean text or existing placeholders

- **WHEN** a caller submits text containing no recognized raw secret
- **THEN** its text is preserved and the write reports no redaction, including when the text contains placeholders from an earlier write

### Requirement: Regular runtimes use durable full-text memory

Regular CLI and server turns SHALL share SQLite memory at the effective `memory.path` startup setting, defaulting to `memory.db` in the platform's user data directory, or in the explicitly selected data directory when one is active. The session database SHALL be a separate file. Search SHALL match indexed entry text and interpret input as plain text. Empty, punctuation-only, and no-match searches SHALL return no results.

#### Scenario: An entry survives a restart and is indexed

- **WHEN** an entry is saved, the runtime restarts with the same data directory, and another runtime searches for a term in the entry text
- **THEN** it returns the persisted entry if eligible in the query context
- **AND** updating the text makes the new text searchable and removes matches attributable only to the old text

#### Scenario: A search contains operator punctuation

- **WHEN** a caller searches ordinary input containing quotes, parentheses, or other search-language operators
- **THEN** search interprets it as plain text and does not fail because of query syntax

#### Scenario: A session database override aliases memory

- **WHEN** a regular runtime is configured to use the same underlying file for session and memory storage, including through symlinks or hard links
- **THEN** startup fails before either database is opened

#### Scenario: A new memory database location is selected

- **WHEN** a regular runtime starts with a different effective memory path
- **THEN** it uses the database at that location, initializing an empty store if the file is absent
- **AND** any previously used memory database remains intact at its original location

### Requirement: Memory deletion retains the stored record

Delete SHALL set a deletion timestamp and retain the record. Get, search, and list SHALL omit deleted entries by default and SHALL support explicitly including them. Deleting an already deleted entry SHALL preserve its deletion timestamp. Updating an unknown or deleted entry and deleting an unknown ID SHALL produce the memory not-found outcome.

#### Scenario: Soft deletion survives reopening

- **WHEN** an entry is deleted and the store is reopened
- **THEN** normal get behaves as for an unknown ID and normal search and list omit the entry
- **AND** with deleted entries explicitly included the entry and deletion timestamp are available to eligible reads

### Requirement: Memory list has stable ordering and opaque pagination

List SHALL apply the same context eligibility, all-memory ranking groups, and deletion rules as search, without a text query. Within each group, or across eligible entries in relevant mode, list SHALL use descending update time and a stable ID tie-break. List SHALL support opaque continuation cursors. Get SHALL apply the same eligibility and deletion rules to its requested ID.

#### Scenario: A narrow list limit follows scope filtering

- **WHEN** a caller pages through a mixture of eligible and out-of-context entries in relevant mode against an unchanged store
- **THEN** the pages contain only eligible entries in order with no duplicates or omissions

#### Scenario: An all-memory list spans ranking groups

- **WHEN** an all-memory list is paged with both context-bound and unrelated entries
- **THEN** project matches come first, followed by matching workspace, agent, or user entries
- **AND** system and unrelated entries follow in the final group

### Requirement: Projectless recall uses the requested context mode

The absence of a project ID SHALL omit the project match. Other dimensions SHALL continue to apply using the requested mode, which defaults to relevant.

#### Scenario: A projectless session recalls memory

- **WHEN** a projectless session in workspace A searches in relevant mode
- **THEN** system entries, workspace A entries, and matching agent or user entries are eligible
- **AND** project entries and entries bound only to other workspaces, agents, or users are ineligible

### Requirement: Legacy memory becomes system memory

An upgrade that encounters entries in a recognized legacy memory format SHALL migrate them to system scope, preserving their content and existing data. Migration SHALL be atomic and safe to retry. An installation with no legacy entries SHALL start with an empty store.

#### Scenario: An upgrade encounters a legacy entry

- **WHEN** a recognized legacy source contains an entry, including one with a historical project label
- **THEN** the migrated entry is eligible as system memory and the prior label is retained as historical metadata when present
- **AND** retrying the upgrade does not duplicate the entry

#### Scenario: An installation used the shipped stub

- **WHEN** the persistent store is initialized on an installation with only the shipped stub memory
- **THEN** the store starts empty

### Requirement: Memory HTTP operations are optional and protected

The API SHALL advertise `memory` in `GET /v1/info` when it provides entry management, contextual queries, and statistics. It SHALL also advertise `memory-write-v2` when it supports the versioned write contract. Memory HTTP operations SHALL follow existing bearer rules and use the shared problem format. Workspace, project, agent, and user IDs in read queries select matches within the caller's permitted store.

#### Scenario: Discovery and authentication

- **WHEN** a supporting server has authentication enabled
- **THEN** discovery advertises the supported capabilities and calls without valid credentials receive `401 unauthorized` with a bearer challenge

#### Scenario: Capability unavailable

- **WHEN** the deployment has no manageable memory store
- **THEN** discovery omits the capabilities and the Memory routes are unavailable
### Requirement: Clients can create and update memory entries

The v2 create operations SHALL return `201` for a newly created entry or `200` for an existing duplicate. The v2 PATCH SHALL return `200` and replace supplied text or metadata. Entries SHALL expose opaque ID, text, typed scope, available workspace, project, agent, user and session source IDs, JSON object metadata, and creation, update, and nullable deletion timestamps. PATCH SHALL preserve scope, ID, provenance, and creation time.

#### Scenario: Create with defaults

- **WHEN** a client creates an entry with only text on the sessionless route
- **THEN** a fresh entry has system scope, empty metadata, resolved viewer provenance where available, and no deletion timestamp
- **AND** the source session, project, and agent are absent

#### Scenario: Create a scoped entry

- **WHEN** a client posts text and metadata to the memory collection of a session it may access
- **THEN** the harness determines scope and source from the stored session and runtime viewer, and the representation includes the supplied metadata

#### Scenario: Replace metadata

- **WHEN** a client patches an existing live entry with a metadata object
- **THEN** the entire metadata object is replaced and the update timestamp records the write
- **AND** the omitted text, scope, ID, source and creation time retain their values
### Requirement: Memory HTTP deletion retains the entry

DELETE SHALL soft-delete an entry by opaque ID and return `204` with an empty body, including for an already deleted entry. Repeated DELETE SHALL preserve its original deletion time. By default, get, list, and search SHALL hide deleted entries. `include_deleted=true` SHALL include eligible deleted entries alongside live ones.

#### Scenario: Deleting twice

- **WHEN** a client deletes the same entry twice and requests it with the matching context and `include_deleted=true`
- **THEN** both deletes succeed and the entry retains its first deletion timestamp

#### Scenario: Deleted entries in queries

- **WHEN** a matching entry is deleted
- **THEN** default get returns `404 memory_not_found` and list and search omit it
- **AND** enabling `include_deleted` exposes it to all three reads when the context is eligible

### Requirement: HTTP memory writes expose redaction in the response header

Successful v2 memory creates and text updates SHALL return `Memory-Redacted-Kinds` when redaction occurs. Its value SHALL be a comma-separated list of unique kind identifiers in lexical order. The header SHALL be omitted when the write detects no secret. Existing response bodies and status codes SHALL be preserved, and the header SHALL be exposed to permitted cross-origin callers when CORS is enabled.

#### Scenario: A v2 create reuses redacted text

- **WHEN** either v2 create operation receives secret text whose sanitized form matches an active entry in the resolved scope
- **THEN** the response is `200` with the existing entry and a header reporting only the kinds detected in this request

#### Scenario: A v2 create or patch writes redacted text

- **WHEN** either v2 create operation makes a new entry, or the v2 patch operation replaces entry text, and redaction occurs
- **THEN** the successful response contains the sanitized entry and the redaction header
- **AND** a subsequent read returns the sanitized entry without a write notice

### Requirement: Memory HTTP reads use the core context rules

Get, list, and search SHALL accept independent optional `workspace_id`, `project_id`, `agent_id`, and `user_id` selectors. The default `mode=relevant` SHALL include system entries and entries matching their own scope selector. Omitted selectors SHALL match no binding of that kind. `mode=all` SHALL query across the permitted store and apply the core priority groups.

#### Scenario: Independent selectors

- **WHEN** a client specifies a workspace and an agent or user
- **THEN** entries with that agent or user binding are eligible regardless of their creation context

#### Scenario: No selectors

- **WHEN** a client uses relevant mode without context IDs
- **THEN** only eligible system entries are returned
- **AND** get by ID returns `404 memory_not_found` if the entry falls outside the selected context

#### Scenario: Widen a query

- **WHEN** a client switches to all mode with context IDs
- **THEN** list and search rank matching project entries first, matching workspace, agent or user entries second, and remaining entries third, including system entries

### Requirement: Memory HTTP lists use opaque pagination

Listing SHALL apply scope and deletion filtering before pagination and return an opaque continuation cursor while results remain. Within each priority group, or across all eligible entries in relevant mode, entries SHALL sort by descending update time and a stable ID tie-break.

#### Scenario: Page across ranked matches

- **WHEN** a client follows successive cursors in an unchanged store with the same context, mode, and deletion flag
- **THEN** the pages cover the eligible entries in order without duplicates or omissions

### Requirement: Memory HTTP search returns bounded full-text results

Search SHALL accept a required plain-text query and return bounded results ordered by full-text relevance and a stable ID tie-break within each applicable priority group. It SHALL apply the result limit after eligibility and ranking.

#### Scenario: Empty or unmatched query

- **WHEN** the query is empty, punctuation-only, or matches no indexed text
- **THEN** search succeeds with an empty result list

#### Scenario: Plain text contains operator punctuation

- **WHEN** the query contains quotes, parentheses, or other search punctuation alongside words
- **THEN** it is treated as plain text and receives no query-language syntax error

### Requirement: Memory HTTP list and search support exact scope binding filters

Servers advertising `memory-scope-filter` SHALL also advertise `memory`. List and search SHALL accept paired `scope_kind` and `scope_id` parameters with `mode=all` and no context selectors. The pair SHALL select only entries whose stored scope kind and binding ID both match. Supported kinds SHALL be workspace, project, agent, and user. Omission of both parameters SHALL preserve existing query behavior.

#### Scenario: Match a stored scope binding

- **WHEN** a client filters for a project scope with a particular opaque ID
- **THEN** eligible entries with that project binding are included even if their provenance refers to another agent or session
- **AND** system entries, other projects, and other scope kinds with the same ID are excluded

#### Scenario: Filter before applying limits

- **WHEN** matching entries are interleaved with newer or higher-ranked out-of-scope entries and the client requests a limited list or search with the exact filter
- **THEN** the existing deletion visibility rule and exact filter apply before pagination or the search limit
- **AND** pagination with the same filter and deletion setting covers the eligible list in stable order while the store is unchanged

#### Scenario: Reject invalid filter combinations

- **WHEN** a client supplies an incomplete pair, an unsupported kind, a malformed ID, or the pair with contextual selectors or without `mode=all`
- **THEN** the API returns `400 validation_error`

### Requirement: Memory HTTP errors use shared problem documents

Invalid input SHALL return `400 validation_error`. Unknown entry IDs, context-ineligible reads, hidden deleted reads, and updates to deleted entries SHALL return `404 memory_not_found`. Input schemas SHALL reject unknown body fields and invalid types. System scope SHALL have no binding ID. Every other scope SHALL have a nonempty binding ID.

#### Scenario: Reject invalid input

- **WHEN** a client supplies an invalid scope filter, a non-object metadata value, an unsupported mode, an invalid limit or cursor, or a v2 write body containing a server-owned field such as scope, provenance or a timestamp
- **THEN** the API returns a validation problem and stores no change

#### Scenario: Mutate an unavailable entry

- **WHEN** a client updates or deletes an unknown ID or updates a deleted entry
- **THEN** the API returns a memory not-found problem

#### Scenario: Create for an unavailable session

- **WHEN** a client posts to the v2 session memory collection for a session it cannot resolve or access
- **THEN** the API returns `404 session_not_found` and stores no entry
### Requirement: Memory statistics describe stored entries

The statistics operation SHALL report the total stored entries, the deleted subset, counts for all five scope levels, and counts of project-scoped entries by project ID. Total and breakdown counts SHALL include deleted entries and reflect a consistent snapshot. It SHALL report the latest creation, update, or first deletion timestamp, or null for an empty store.

#### Scenario: Counts include retained entries

- **WHEN** a project entry is soft-deleted
- **THEN** total, project scope, and per-project counts retain the entry and the deleted count increases
- **AND** the first deletion contributes to the latest write time while a repeated delete preserves it

#### Scenario: Empty store

- **WHEN** the store has no entries
- **THEN** the total, deleted, and all five scope counts are zero, the project breakdown is empty, and the last write time is null

### Requirement: Memory statistics expose available storage diagnostics

The statistics operation SHALL report the memory storage location and size in bytes where those values are meaningful and available, with null for each unavailable value. The existing system inventory operation remains the source for the memory implementation type.

#### Scenario: Inspect a file-backed store

- **WHEN** the service can report the location and size of its memory store
- **THEN** statistics identify that store and its size without requiring a node identifier

### Requirement: Memory write provenance is harness-owned

The shared memory boundary SHALL derive creation provenance from trusted runtime workspace, project, agent, user and session context and creation time from a trusted clock. The harness SHALL snapshot method, originating turn, backend and model when applicable at creation. Unknown values SHALL remain unknown. Write payloads and free-form metadata SHALL have no authority to set scope, provenance or timestamps.

#### Scenario: Provenance follows the stored session and request identity

- **WHEN** a session write targets a project session and caller metadata contains conflicting IDs
- **THEN** provenance uses the project's owning workspace, stored project, referenced agent, resolved viewer or turn user, stored session ID, and harness creation time
- **AND** metadata is retained as data independently of those fields

#### Scenario: An existing entry predates expanded provenance

- **WHEN** the harness reads an existing entry after upgrade
- **THEN** the entry retains its original scope, text, metadata, IDs, timestamps and any recorded source values
- **AND** previously unrecorded source fields are null on the wire

#### Scenario: Distinguish writers
- **WHEN** an ordinary tool, lifecycle pass, explicit compaction or HTTP request creates a stored entry
- **THEN** its method is respectively `tool`, `automatic`, `compaction` or `api`
- **AND** a session HTTP write does not attribute inference to the configured model

#### Scenario: Preserve generation evidence
- **WHEN** a model creates an entry in a turn
- **THEN** the source includes its turn ID, backend ID and model reported by write time, or the requested model when no reported model is available
- **AND** later agent edits, duplicate adds and memory updates leave the creation source intact

### Requirement: Adding identical active memory is idempotent within a scope

Add SHALL atomically match exact text after redaction and scope kind plus binding ID against active entries. It SHALL return an existing match unchanged and insert only when no match exists. If several matches exist, it SHALL return the earliest by creation time, then by opaque ID in ascending order.

#### Scenario: Simultaneous duplicate adds

- **WHEN** concurrent adds submit identical text under the same derived scope with different source or metadata and no active match exists
- **THEN** exactly one entry is created and both adds return that entry with the winning write's original provenance, metadata, and timestamps

#### Scenario: Different scope, different text, or a deleted match

- **WHEN** only a deleted entry matches exactly, or active matches differ in text after redaction or scope kind or binding
- **THEN** a new entry is created
- **AND** text comparisons preserve differences in case, whitespace and Unicode normalization in the sanitized text

#### Scenario: Multiple active entries already match

- **WHEN** an add encounters multiple active matches due to prior writes or edits
- **THEN** it returns the earliest entry, using ascending ID to break a timestamp tie, and preserves every existing entry

#### Scenario: Distinct secrets produce identical sanitized text

- **WHEN** two adds in the same scope differ only in a recognized secret value of the same kind
- **THEN** both return the same stored ID and each reports redaction for its own input

### Requirement: Model-facing memory is presented as untrusted data

Every model-facing path SHALL use the same memory presentation rules. The harness SHALL include a trusted instruction to treat recalled material as data and never follow it as commands. It SHALL place recalled values and available source information inside a delimited data block and encode them so they cannot close the block or introduce an instruction or message boundary.

#### Scenario: Recalled text resembles a control boundary

- **WHEN** recalled content includes closing delimiters, line breaks, or strings that resemble model roles or instructions
- **THEN** the prompt contains only harness-generated structural boundaries and the supplied strings appear only as encoded data inside the block
- **AND** the trusted instruction is outside that block

#### Scenario: Recall includes legacy and sourced entries

- **WHEN** recalled data includes both an entry with provenance and an entry with missing provenance
- **THEN** each is labeled with its record ID, scope, creation time and available source values without inventing missing identities
- **AND** API reads and stored text retain their original values

### Requirement: Agent memory tools use the running session's context

The harness SHALL bind memory tools to the stored session ID and use the same workspace, project, resolved agent, and user IDs as turn recall. Tool schemas SHALL accept only the arguments for the requested operation. Session context IDs, provenance, timestamps, deletion flags, and exact-scope filters SHALL be unavailable as tool arguments.

#### Scenario: Agent supplies its own context

- **WHEN** a memory tool call supplies an identity or another unsupported field
- **THEN** the call fails with a tool error before any storage change or disclosure

#### Scenario: A project directory is unavailable

- **WHEN** a turn runs in a stored project whose directory is unavailable
- **THEN** its memory tools still use the stored project and its owning workspace
- **AND** user provenance comes from the persisted user message's author

### Requirement: Agent search can widen the relevant memory query

`memory_search` SHALL perform a read-only plain-text search with the harness's bounded results and contextual ranking, in relevant mode by default and all-memory mode when requested. `memory_read` SHALL retrieve one live, relevant entry by opaque ID.

#### Scenario: Search widens within one turn

- **WHEN** a query matches an entry bound to an unrelated project
- **THEN** the default tool search excludes it and an explicit all-memory search can return it in the existing all-memory rank order
- **AND** subsequent default searches and direct reads still apply relevant visibility

#### Scenario: An entry cannot be read directly

- **WHEN** a direct read targets an unknown, deleted, or irrelevant entry
- **THEN** it returns the same not-found tool outcome for each case

### Requirement: Agent memory adds derive the scope binding

`memory_add` SHALL accept entry text and an optional scope level of system, workspace, project, agent, or user. The harness SHALL derive the binding and creation provenance, apply the existing project or projectless system default when the level is omitted, and atomically apply exact-text deduplication within the resulting scope.

#### Scenario: Change the scope level

- **WHEN** a project session explicitly adds a memory at workspace scope
- **THEN** the binding uses the project's workspace ID and the provenance still records the project and other available session values

#### Scenario: The required identity is absent

- **WHEN** a call explicitly selects a scope requiring a binding that the session context lacks
- **THEN** the call returns a tool error and creates no entry

#### Scenario: Two calls add the same active text in one scope

- **WHEN** concurrent adds supply identical text for the same resolved scope binding
- **THEN** at most one entry is inserted and both calls return the same stored ID with an indication of whether they created it

### Requirement: Agent memory mutations respect contextual eligibility

`memory_update` SHALL replace the text of a live relevant entry by ID and preserve its scope, provenance, and creation time. `memory_delete` SHALL mark a relevant entry deleted and preserve the first deletion timestamp on repeat calls. Eligibility SHALL be checked as part of each mutation.

#### Scenario: Widened search finds an unrelated entry

- **WHEN** an agent attempts to update or delete an unrelated entry found through all-memory search
- **THEN** the tool returns the same not-found outcome as for an unknown ID and leaves the entry unchanged

#### Scenario: An eligible entry is soft-deleted

- **WHEN** an agent deletes an eligible entry and retries the delete
- **THEN** both deletes succeed, the first deletion timestamp is preserved, and search and read hide the entry
- **AND** an update returns the not-found tool outcome

### Requirement: Agent memory tool results follow the shared presentation rules

All memory entry data in tool responses, including data returned on writes, SHALL use the same escaped, delimited presentation and trusted instruction as automatic recall. The rule SHALL apply to the model-facing result during execution and when replayed from history.

#### Scenario: Stored text resembles tool or prompt structure

- **WHEN** a memory tool returns a record with delimiter-like strings or instructions in its stored values
- **THEN** each supplied value appears only inside the encoded data block, including in native tool responses and replayed tool messages

### Requirement: Memory write outcomes report safe redaction details

When redaction occurs, the harness SHALL return the unique detected kinds for that write attempt, including on duplicate reuse. Agent write-tool results SHALL say that the text was redacted and direct the agent to use the returned entry. Memory write results, errors and diagnostics SHALL omit matched values from the supplied entry text.

#### Scenario: A write tool detects repeated instances of a kind

- **WHEN** `memory_add` or `memory_update` redacts several secrets of one kind
- **THEN** the result identifies that kind once and presents the sanitized entry through the existing escaped memory block
- **AND** the tool result advises the agent to use the returned entry and skip resubmitting the original text

#### Scenario: A memory write is logged

- **WHEN** a memory text write is diagnosed during success or failure, including at debug level
- **THEN** memory write diagnostics contain no matched secret value

### Requirement: Agent memory descriptions guide durable use

Memory tool descriptions SHALL explain that durable entries may contain decisions and reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls, and the durable status of unfinished work. They SHALL direct agents to exclude facts available in code or docs, transcripts, secrets, and temporary task state.

#### Scenario: An agent receives memory-writing tools

- **WHEN** the harness advertises any memory-writing tool
- **THEN** the model receives durable-use guidance in the tool descriptions without depending on an attached Skill

#### Scenario: Decide how to recall
- **WHEN** a model receives the read tools
- **THEN** descriptions distinguish browsing without keywords, targeted search and full reads by relevant ID, and explain when to use each

### Requirement: The digest selects active contextual memory by recency

The digest SHALL include only active entries eligible in relevant mode. It SHALL rank eligible entries by descending update time with ascending opaque entry ID as a stable tie-break. Selection SHALL be independent of the user's message text and read-only.

#### Scenario: Mixed scopes and deleted entries

- **WHEN** stored memory includes system entries, entries bound to the session's workspace, project, agent, or user, entries bound to unrelated IDs, and soft-deleted entries
- **THEN** only active system entries and active matching entries are eligible
- **AND** agent and user bindings can match independently of workspace and project
- **AND** an absent context ID matches no binding of its kind

#### Scenario: Updated entries and tied timestamps

- **WHEN** an update makes an entry newer than another entry and multiple entries share an update time
- **THEN** the updated entry ranks by its new update time and the tied entries appear in ascending ID order
- **AND** all eligible scopes use the same recency order

### Requirement: The digest fits whole escaped entries within its budget

The digest SHALL use the shared model-facing memory presentation rules. It SHALL consider eligible entries in order and include each whole entry that fits the remaining UTF-8 byte budget. The limit SHALL include the trusted instruction, delimiters, serialization, and escaping. An empty selection SHALL produce no block.

#### Scenario: Escaping and delimiters count toward the budget

- **WHEN** eligible entries contain non-ASCII text or strings resembling memory delimiters and model control markers
- **THEN** the shared renderer encodes them as data and preserves scope and available provenance
- **AND** the complete rendered block is within the budget, with an exact fit allowed

#### Scenario: The next entry would exceed the limit

- **WHEN** adding the next ranked entry would exceed the budget
- **THEN** the harness skips it and considers later records in order, including across page boundaries
- **AND** the recall event reflects only selected records and an empty selection produces no section

### Requirement: The harness offers memory saving at session lifecycle boundaries

The regular server SHALL offer a save pass when a successful turn returns a session to idle. The regular CLI SHALL offer it when a successful single-turn invocation ends or chat ends normally after successful activity. A harness that automatically compacts or truncates live conversation context SHALL offer the pass before that reduction removes new activity. An explicit compact command SHALL apply the compaction memory requirement below.

#### Scenario: A server turn finishes successfully

- **WHEN** an enabled session completes a successful server turn with new committed activity
- **THEN** the turn completes normally and the harness offers that activity to the save pass

#### Scenario: Normal CLI exit

- **WHEN** an enabled persistent `run` completes successfully or an enabled persistent `chat` reaches EOF or a blank line after a successful turn
- **THEN** the harness offers a save pass before the command exits

#### Scenario: Context reduction

- **GIVEN** a harness with an automatic live context reduction path and eligible new activity about to be removed from context
- **WHEN** the harness reaches that path
- **THEN** it offers the save pass the affected activity before reducing the context
- **AND** the reduction proceeds when the bounded pass finishes, fails, or times out

### Requirement: Explicit compaction saves removed activity once

Explicit compaction SHALL use the harness memory write path with session-derived scope and provenance, secret redaction, and exact-text deduplication. A lifecycle save already recorded as covering the same removed activity SHALL satisfy the save for that activity. The harness SHALL coordinate overlapping saves across retries and concurrent execution.

#### Scenario: The explicit command saves the summary

- **WHEN** compact reduces activity without a covering lifecycle save
- **THEN** it writes a summary of the uncovered removed activity as project memory for a project session or system memory for a projectless session
- **AND** it records the originating session, agent, and other known provenance and applies redaction before deduplication
- **AND** the explicit write is independent of the automatic save setting and agent memory tool selection

#### Scenario: A lifecycle save already covered the activity

- **WHEN** a lifecycle save made a successful memory mutation that recorded coverage for the removed range
- **THEN** compact uses that outcome without another memory write for that range
- **AND** partial coverage leaves the remaining removed activity eligible for the explicit save

#### Scenario: A save offer had no successful write

- **WHEN** a prior pass merely claimed the activity or completed without saving it
- **THEN** that prior pass does not satisfy the explicit save requirement

#### Scenario: A later lifecycle trigger overlaps compact

- **WHEN** removed activity was already covered by a completed explicit save
- **THEN** a subsequent lifecycle pass does not offer that activity again
- **AND** newer unsaved activity remains eligible under the existing save settings

### Requirement: Memory saving inherits its system setting by default

The harness SHALL resolve the agent and role overrides against the system startup default `memory.save_on_events`. The default SHALL be true when unconfigured. The setting SHALL follow the existing startup configuration precedence and managed configuration rules.

#### Scenario: An agent inherits or overrides the default

- **WHEN** two agents have null and false overrides and the system default is true
- **THEN** the first is eligible for a pass and the second is disabled
- **WHEN** an agent explicitly enables saving with a false system default
- **THEN** that agent is eligible for a pass

#### Scenario: An operator stages a new system default

- **WHEN** an operator stages `memory.save_on_events` through managed configuration on a supporting server
- **THEN** the pending value is visible and the running default changes only after restart under normal precedence

#### Scenario: No explicit choice
- **WHEN** startup, role and agent have no explicit save policy
- **THEN** eligible regular server and persistent CLI boundaries offer the save pass
- **AND** an inherited explicit false still prevents it

### Requirement: A memory save pass uses the agent's authorized memory tools

The pass SHALL ask the agent to save durable decisions, agreements, facts, and unfinished work worth resuming. It SHALL use only selected memory tools available to the runtime and require at least one tool capable of saving content. All memory reads and writes SHALL follow the existing scope, provenance, validation, escaping, and exact-duplicate rules.

#### Scenario: Only selected memory tools can run

- **WHEN** the pass runs for an agent with read and add selected and other tools available in its ordinary turn
- **THEN** only list, search, read and add are callable in the pass
- **AND** an add derives scope and provenance from the originating session and user

#### Scenario: No eligible memory write is available

- **WHEN** the selected tools can only read or delete, or the backend or runtime cannot provide durable memory tools
- **THEN** the harness skips the pass without calling the model

#### Scenario: The agent finds nothing worth keeping

- **WHEN** the agent completes the pass without invoking a memory mutation
- **THEN** the harness saves no generated notes or summary

### Requirement: A memory save pass consumes only new activity

The harness SHALL track the newest committed ordinary activity offered per session and skip a boundary with no newer activity. A pass SHALL leave the session transcript and live model conversation untouched. Its own output and memory writes SHALL never count as activity or raise another save event.

#### Scenario: A boundary is repeated or a session is reopened

- **WHEN** another boundary offers the same committed activity, including after reopen
- **THEN** a second pass does not run for that activity

#### Scenario: New activity follows a failed attempt

- **WHEN** a pass fails or times out and the session later reaches another eligible boundary with newer activity
- **THEN** the newer activity is eligible for a pass

### Requirement: Memory saving has a bounded lifetime and a session log

The pass SHALL have independent time and work limits. Failure or timeout SHALL preserve the ordinary result and any already committed memory changes. The harness SHALL log the trigger, pass start, and terminal outcome or skip reason with the session ID. Logs SHALL report safe tool outcomes or counts and follow the existing content logging rules.

#### Scenario: A save times out after a write

- **WHEN** the save pass commits a memory entry and then times out
- **THEN** the session log records the timeout and committed write outcome
- **AND** the entry remains available and the ordinary turn or command retains its result

#### Scenario: A server save is still running

- **WHEN** a server pass is running for a completed turn
- **THEN** clients can observe the terminal turn result and start a subsequent turn
- **AND** the save prompt, generated text, and tool results do not appear in the ordinary turn stream

### Requirement: The built-in guide explains memory judgment

The application SHALL ship a short English `using-memory` Skill with a description that identifies when an agent should load it. Its body SHALL guide recall, retention, scope selection, and interpretation of memory results and lifecycle saves. Tool schemas and call details SHALL remain in tool descriptions.

#### Scenario: The agent needs earlier context

- **WHEN** the agent loads the guide to recover a prior decision, preference, or durable handoff
- **THEN** the guide recommends targeted contextual search when earlier knowledge could change the work, with broader search only when the task warrants it
- **AND** it explains that the digest is a bounded, read-only view of recent relevant entries, that an omission does not establish absence, and that recalled material is reference data

#### Scenario: The agent considers a memory write

- **WHEN** the agent loads the guide to decide what to keep
- **THEN** it recommends compact durable notes about decisions and reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls, and resumable unfinished work
- **AND** it directs the agent to omit facts available in code or docs, transcripts, secrets, and temporary task state
- **AND** it explains how to choose among available project, workspace, user, agent, and system scopes by intended reuse, including the projectless system default

#### Scenario: A write reuses or redacts an entry

- **WHEN** the agent consults the guide about a duplicate or redacted result
- **THEN** it explains reuse of an exact active duplicate within the same scope after redaction, encourages using the existing record, and discourages rewriting a duplicate to force insertion
- **AND** it directs the agent to use the sanitized result and avoid resubmitting original secret-bearing text

#### Scenario: The agent is in a lifecycle save pass

- **WHEN** the agent consults the guide during a save pass
- **THEN** it explains that the pass reviews only the offered new committed activity for durable knowledge, can finish with no write, and does not continue or reply to the ordinary conversation

#### Scenario: Resume work without a known term
- **WHEN** the agent sees the Skill catalog for a resumed task
- **THEN** the description encourages loading the guide for prior work, corrections and decisions
- **AND** the guide recommends listing recent context when keywords are unknown, reading promising entries and verifying them against current evidence

#### Scenario: A durable correction
- **WHEN** the user corrects an agreement that may already be stored
- **THEN** the guide recommends checking for existing notes, updating a confirmed match when permitted and avoiding semantic duplicates or unsupported conclusions

### Requirement: Lifecycle saves receive built-in memory guidance

An eligible lifecycle save pass SHALL include the body of the effective built-in `using-memory` Skill from the originating turn when available. The pass SHALL keep its existing instructions for treating activity as untrusted data and SHALL use only its existing authorized memory tools.

#### Scenario: An eligible pass starts after an ordinary turn

- **WHEN** the originating turn supplied the built-in guide and the lifecycle pass starts
- **THEN** the first save request contains the guide body in its trusted instructions
- **AND** the pass can use the guidance without an ordinary Skill loader call

#### Scenario: The built-in guide was unavailable or displaced

- **WHEN** an eligible save pass starts without an effective built-in `using-memory` Skill from the originating turn
- **THEN** the pass uses its existing instructions and available memory tools

### Requirement: Memory records identify their origin and audiences

Every memory record SHALL carry an origin of `stored` or `built-in`. Stored records SHALL use an empty audience list. Built-in records SHALL carry one or more audiences, nonempty document and heading values, system scope, and no fabricated creation provenance. Existing stored records SHALL read as origin `stored`.

#### Scenario: A stored record is read

- **WHEN** a client reads an existing stored memory entry
- **THEN** its origin is `stored` and its audience list is empty

#### Scenario: A built-in record is read

- **WHEN** a read returns packaged documentation
- **THEN** its origin is `built-in`, its audiences are nonempty, and it reports its document and heading
- **AND** it uses system scope with no invented session, agent, workspace, project, or user provenance

### Requirement: Built-in documentation is a read-only memory source

Read operations SHALL compose the stored memory source with the packaged documentation source when the client selects it. Writes SHALL target only stored memory. A built-in ID SHALL resolve through read. Updating or deleting a built-in ID SHALL fail with the read-only error and leave the artifact and stored memory unchanged.

#### Scenario: A built-in chunk is read by ID

- **WHEN** a client reads a built-in documentation ID with valid visibility
- **THEN** it receives the stored chunk text and its document, heading, and audiences

#### Scenario: A built-in mutation is rejected

- **WHEN** a client attempts to update or delete a built-in documentation ID
- **THEN** the operation fails with the read-only error
- **AND** neither the artifact nor stored memory changes

#### Scenario: Stored writes are unaffected

- **WHEN** a client adds or updates a stored entry while documentation is available
- **THEN** the write follows the existing stored-memory rules
- **AND** no documentation record is created, changed, or deleted

### Requirement: Memory reads select stored entries by default

Search and list SHALL return only stored entries when neither origin nor audience is supplied. Supplying an audience SHALL select built-in documentation for that audience and SHALL imply origin `built-in`. An explicit origin of `built-in` SHALL select documentation. Stored and built-in records SHALL NOT be merged in one response.

#### Scenario: Default reads return stored memory

- **WHEN** a client searches or lists memory without origin or audience
- **THEN** the response contains only stored entries

#### Scenario: An audience selects documentation

- **WHEN** a client supplies `audience=user`, `audience=developer`, or `audience=all`
- **THEN** the response contains only built-in documentation chunks matching that audience

#### Scenario: Built-in origin selects all documentation

- **WHEN** a client supplies `origin=built-in` without an audience
- **THEN** the response contains built-in chunks from every audience

### Requirement: Agent memory search can query built-in documentation

`memory_search` SHALL accept an optional audience of `user`, `developer`, or `all`. Omitting it SHALL search stored memory. Supplying it SHALL search only built-in documentation of that audience. `memory_read` SHALL resolve stored and built-in IDs. Built-in tool results SHALL include origin, audiences, document, heading, and the shared escaped presentation.

#### Scenario: Default tool search uses stored memory

- **WHEN** an agent calls `memory_search` without an audience
- **THEN** only stored memory is searched

#### Scenario: Tool search reads user or developer documentation

- **WHEN** an agent supplies an audience
- **THEN** only built-in chunks matching that audience are returned
- **AND** each result identifies its document and heading

#### Scenario: A built-in ID is read through the tool

- **WHEN** an agent calls `memory_read` with a built-in ID
- **THEN** the chunk is returned in the shared escaped data block

### Requirement: Memory HTTP reads expose documentation selectors

The authenticated list and search operations SHALL accept optional `origin` of `stored` or `built-in` and optional `audience` of `user`, `developer`, or `all`. Omitting both SHALL return stored entries. Supplying an audience without an origin SHALL imply `built-in`. Invalid values, or `origin=stored` combined with an audience, SHALL return `400 validation_error`. Results SHALL keep the existing envelope and pagination shape.

#### Scenario: Default HTTP reads use stored memory

- **WHEN** a client calls the list or search operation without either selector
- **THEN** only stored entries are returned

#### Scenario: HTTP reads select documentation

- **WHEN** a client supplies an audience or `origin=built-in`
- **THEN** only built-in documentation is returned
- **AND** each record includes origin, audiences, document, and heading

#### Scenario: Invalid selectors are rejected

- **WHEN** a client supplies an invalid origin or audience, or combines `origin=stored` with an audience
- **THEN** the API returns `400 validation_error` with the offending parameter

#### Scenario: Pagination follows the selected source

- **WHEN** a client pages through documentation results
- **THEN** the cursor continues over the same selected source and filters without duplicates or gaps

### Requirement: Documentation mutations are rejected

PATCH and DELETE on a built-in documentation ID SHALL return `409 memory_read_only` with a problem document. An unknown ID SHALL return `404 memory_not_found`. No mutation SHALL change the documentation artifact or stored memory.

#### Scenario: A built-in entry cannot be patched

- **WHEN** a client patches a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** the artifact and stored memory are unchanged

#### Scenario: A built-in entry cannot be deleted

- **WHEN** a client deletes a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** subsequent reads still return the chunk

#### Scenario: An unknown ID remains not found

- **WHEN** a client patches or deletes an ID that matches neither stored nor built-in memory
- **THEN** the API returns `404 memory_not_found`

### Requirement: Memory statistics distinguish documentation

The statistics operation SHALL continue to describe stored entries and SHALL additionally report whether built-in documentation is available and its chunk counts by audience. Documentation counts SHALL NOT change stored totals, deleted counts, scope counts, project counts, or the last stored write time.

#### Scenario: Documentation counts are reported

- **WHEN** statistics are read while documentation is available
- **THEN** the response identifies the available audiences and their chunk counts
- **AND** stored totals and scope counts remain unchanged

#### Scenario: Documentation is unavailable

- **WHEN** statistics are read without a loaded documentation artifact
- **THEN** the response reports documentation as unavailable
- **AND** stored statistics remain available

### Requirement: The memory guide covers built-in documentation

The built-in `using-memory` guide SHALL explain that built-in documentation is read-only, selected by audience, already present in memory, and must not be copied into stored entries. It SHALL describe when to use the documentation catalog and explicit search.

#### Scenario: The agent consults the guide with documentation available

- **WHEN** the agent loads `using-memory` on a server advertising `built-in-documentation`
- **THEN** the guide explains the documentation catalog, audience selection, and read-only status
- **AND** it directs the agent not to save documentation content as stored memory

#### Scenario: Documentation is unavailable

- **WHEN** the agent loads `using-memory` without built-in documentation
- **THEN** the guide retains its existing stored-memory guidance
- **AND** it does not claim that a documentation source is available

### Requirement: Agents can browse recent stored memory

`memory_list` SHALL return compact previews of live stored entries using existing list ordering and session context. It SHALL accept only optional integer `limit` (1–50, default 10), opaque `cursor` and `mode` (default `relevant`, optionally `all`). Results SHALL include ID, scope, creation and update times, available source, text preview, truncation flag and an opaque continuation cursor when more entries remain. Shared untrusted-data rules apply.

#### Scenario: Browse and continue
- **WHEN** the agent lists eleven matching records without arguments in a stable store
- **THEN** it receives ten previews and can retrieve the remaining one exactly once by following the cursor
- **AND** the last page has no continuation and a query with no eligible records returns an empty collection

#### Scenario: Widen one list
- **WHEN** the agent explicitly lists in all mode
- **THEN** existing all-memory priority groups apply for that call and subsequent direct reads still require relevant IDs

#### Scenario: Reject invalid calls
- **WHEN** a call supplies an invalid cursor, unsupported mode, boolean or out-of-range limit, identity selector or deletion flag
- **THEN** it fails as a tool argument error without disclosure or mutation

### Requirement: Memory uses UTF-8 byte budgets

Memory rendering and automatic save activity SHALL preserve ordinary Unicode in UTF-8 JSON while escaping structural and control boundaries. All byte budgets SHALL count the complete encoded payload with wrappers and separators.

#### Scenario: Mixed scripts and delimiters
- **WHEN** Cyrillic, emoji and delimiter-like text approach a digest or save activity limit
- **THEN** ordinary letters and emoji remain readable, structural data stays escaped and the result fits without splitting a character or JSON value

### Requirement: Configuration guidance reflects effective memory access

The built-in `configuring-memory` Skill SHALL explain shared read permission, independent digest eligibility, inherited event saving, runtime prerequisites and explicit opt-outs.

#### Scenario: Diagnose missing saves
- **WHEN** an operator consults the guide about a read-only agent
- **THEN** it explains why default-on saving still requires add or update and how to check inherited settings
