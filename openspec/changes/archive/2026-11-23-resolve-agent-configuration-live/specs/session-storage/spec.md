# Spec Delta

## MODIFIED Requirements

### Requirement: Create stores an immutable agent snapshot

A session SHALL reference a stored agent by opaque ID and SHALL NOT store a copy of the agent configuration or attached Skill values. Resolving an active agent and storing its reference SHALL be atomic. A session read SHALL resolve the current configuration of its referenced agent.

#### Scenario: Create returns a session with its agent reference

- **WHEN** a store creates a session from an active agent and a title
- **THEN** the returned session carries the agent ID and stored title
- **AND** the session does not carry a separately stored agent configuration

#### Scenario: Continued session resolves current settings

- **WHEN** a session is continued after its agent or an attached Skill is edited
- **THEN** the session resolves the agent's current settings and current attached Skill values

#### Scenario: A running turn retains its resolved settings

- **WHEN** an agent or attached Skill is edited after a turn has started
- **THEN** that running turn continues using the configuration it resolved at start
- **AND** a later turn resolves the edited configuration

#### Scenario: Archived agent remains usable by existing sessions

- **WHEN** an agent referenced by a session is archived
- **THEN** the existing session can still resolve the archived agent's current configuration
- **AND** the archived agent remains unavailable for new sessions

### Requirement: Inline session creation resolves to a persisted agent

Existing CLI and HTTP creation paths SHALL resolve to a persisted agent and store only its reference in the session. They SHALL preserve request validation and title behavior, and SHALL NOT create per-session configuration overrides.

#### Scenario: Inline configuration is persisted as agent configuration

- **WHEN** a caller creates a session through the supported inline compatibility path
- **THEN** the supplied configuration is resolved to a persisted agent before the session is stored
- **AND** the session stores only that agent's reference

#### Scenario: New session references an active agent

- **WHEN** a caller creates a session from an agent ID
- **THEN** the session references that active agent and later resolves its current configuration

#### Scenario: The implicit agent has been archived

- **WHEN** a caller creates a session inline after the implicit agent is archived
- **THEN** creation uses a persisted active successor with the requested agent settings
- **AND** the archived agent and its existing session references are preserved

### Requirement: Existing sessions acquire durable agent references

Migration SHALL create or reconcile agent records and session references transactionally while retaining recoverable agent IDs, session metadata, messages, turns and authorship. Session configuration copies SHALL be removed after reconciliation so each session resolves its referenced agent as the single source of truth. Migration SHALL use the existing verified versioned backup policy.

#### Scenario: Migrate historical snapshots

- **WHEN** a database contains sessions with recoverable agent configuration
- **THEN** migration preserves or creates the matching durable agent record and references it from each session
- **AND** removes the copied session configuration after reconciliation
- **AND** preserves session history, metadata, turn records and message authors

#### Scenario: Historical sessions share an agent ID but differ in settings

- **WHEN** sessions with the same legacy agent ID contain different configuration copies
- **THEN** migration reconciles them to one durable agent record using the established recovery rule
- **AND** every session references that same agent and keeps its history and reported agent ID

#### Scenario: Legacy data has no known model or agent

- **WHEN** an older session has no recorded model or recoverable agent identity
- **THEN** migration retains backend-default model behavior and supplies an internal reference where needed
- **AND** unknown historical authors remain unknown

#### Scenario: Upgrade fails

- **WHEN** backup verification or the agent migration fails
- **THEN** opening fails with the pre-upgrade schema version and data intact
- **AND** any existing backup is preserved

## ADDED Requirements

### Requirement: Session reads resolve the current agent record

Every session read SHALL resolve the current referenced agent configuration and attached Skills from durable agent and Skill records. Agent edits SHALL be visible to existing sessions without rewriting their message history.

#### Scenario: Agent changes appear in a session read

- **WHEN** a session is read after its agent's settings or attachments change
- **THEN** the returned session reflects the current agent and Skill values

#### Scenario: Missing referenced agent

- **WHEN** a session references an agent record that cannot be resolved
- **THEN** the session retains its stored reference and reports configuration as unavailable
