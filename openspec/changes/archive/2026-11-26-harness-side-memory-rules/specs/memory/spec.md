# Spec Delta

## MODIFIED Requirements

### Requirement: Memory entries carry the creating session's project

Each entry SHALL have one scope of system, workspace, project, agent, or user. A non-system scope SHALL carry its binding ID. For new session-originated entries the harness SHALL use project scope with the session's stored project ID when present and system scope otherwise. New entries created outside a session SHALL use system scope.

#### Scenario: A project session creates an entry

- **WHEN** a memory write targets a session associated with a project
- **THEN** the scope carries that session's stored project ID, including when the project has no usable directory

#### Scenario: A projectless write or legacy entry

- **WHEN** a projectless session creates an entry or an upgrade encounters a recognized legacy entry without a project label
- **THEN** it is available at system scope and its content is preserved

### Requirement: Memory exposes an asynchronous backend-independent contract

Internal callers SHALL use asynchronous add, get, search, update, delete, and list operations at the shared harness boundary. IDs and cursors SHALL be opaque. Entries SHALL contain plain text, creation and update timestamps, a scope, creation provenance with optional IDs, and free-form JSON object metadata. Provenance SHALL remain independent of scope.

#### Scenario: An entry is saved and retrieved

- **WHEN** a caller adds an entry with text and metadata in resolved runtime context
- **THEN** the service returns an opaque ID, harness-assigned timestamps, scope, and provenance, and get returns the stored values

#### Scenario: An entry is updated

- **WHEN** a caller updates a live entry's text or metadata
- **THEN** subsequent reads reflect the changes and retain its ID, creation timestamp, scope, and provenance
- **AND** the harness sets the update timestamp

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

## ADDED Requirements

### Requirement: Memory write provenance is harness-owned

The shared memory boundary SHALL derive creation provenance from trusted runtime workspace, project, agent, user and session context and creation time from a trusted clock. Missing dimensions SHALL remain absent. Write payloads and free-form metadata SHALL have no authority to set scope, provenance or timestamps.

#### Scenario: Provenance follows the stored session and request identity

- **WHEN** a session write targets a project session and caller metadata contains conflicting IDs
- **THEN** provenance uses the project's owning workspace, stored project, referenced agent, resolved viewer or turn user, stored session ID, and harness creation time
- **AND** metadata is retained as data independently of those fields

#### Scenario: An existing entry predates expanded provenance

- **WHEN** the harness reads an existing entry after upgrade
- **THEN** the entry retains its original scope, text, metadata, IDs, timestamps and any recorded source values
- **AND** previously unrecorded provenance is absent

### Requirement: Adding identical active memory is idempotent within a scope

Add SHALL atomically match exact text and scope kind plus binding ID against active entries. It SHALL return an existing match unchanged and insert only when no match exists. If several matches exist, it SHALL return the earliest by creation time, then by opaque ID in ascending order.

#### Scenario: Simultaneous duplicate adds

- **WHEN** concurrent adds submit identical text under the same derived scope with different source or metadata and no active match exists
- **THEN** exactly one entry is created and both adds return that entry with the winning write's original provenance, metadata, and timestamps

#### Scenario: Different scope, different text, or a deleted match

- **WHEN** only a deleted entry matches exactly, or active matches differ in text or scope kind or binding
- **THEN** a new entry is created
- **AND** text comparisons preserve differences in case, whitespace and Unicode normalization

#### Scenario: Multiple active entries already match

- **WHEN** an add encounters multiple active matches due to prior writes or edits
- **THEN** it returns the earliest entry, using ascending ID to break a timestamp tie, and preserves every existing entry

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
