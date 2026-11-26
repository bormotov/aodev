# Spec Delta

## ADDED Requirements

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

### Requirement: Agent memory descriptions guide durable use

Memory tool descriptions SHALL explain that durable entries may contain decisions and reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls, and the durable status of unfinished work. They SHALL direct agents to exclude facts available in code or docs, transcripts, secrets, and temporary task state.

#### Scenario: An agent receives memory-writing tools

- **WHEN** the harness advertises any memory-writing tool
- **THEN** the model receives durable-use guidance in the tool descriptions without depending on an attached Skill

## MODIFIED Requirements

### Requirement: Memory entries carry the creating session's project

Each entry SHALL have one scope of system, workspace, project, agent, or user. A non-system scope SHALL carry its binding ID. By default, new session-originated entries SHALL use project scope with the session's stored project ID when present and system scope otherwise. An agent memory add with an explicit scope level SHALL follow the agent memory add rules. New entries created outside a session SHALL use system scope.

#### Scenario: A project session creates an entry

- **WHEN** a memory write targets a session associated with a project and uses the default scope
- **THEN** the scope carries that session's stored project ID, including when the project has no usable directory

#### Scenario: A projectless write or legacy entry

- **WHEN** a projectless session creates an entry with the default scope or an upgrade encounters a recognized legacy entry without a project label
- **THEN** it is available at system scope and its content is preserved
