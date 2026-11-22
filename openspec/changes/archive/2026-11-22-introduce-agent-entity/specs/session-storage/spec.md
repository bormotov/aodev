# Session storage spec delta

## MODIFIED Requirements

### Requirement: Create stores an immutable agent snapshot

A session SHALL reference a stored agent by opaque ID and keep the configuration resolved at session creation as an immutable snapshot. The snapshot SHALL retain the agent name, backend ID, model reference or backend-default selection, system prompt, and effective step limit. Resolving an active agent and storing its reference and snapshot SHALL be atomic.

#### Scenario: Create returns a session carrying the agent snapshot

- **WHEN** a store creates a session with an agent configuration and a title
- **THEN** the returned session carries the agent ID, resolved snapshot, and stored title

#### Scenario: Continued session uses the stored snapshot

- **WHEN** a session is created and later continued after its agent is edited or archived
- **THEN** the continuation runs with the agent configuration captured at creation, subject to existing turn overrides

#### Scenario: A later session sees agent edits

- **WHEN** a new session selects the same active agent after an edit
- **THEN** the new snapshot contains the edited configuration and the same agent ID
- **AND** the earlier snapshot retains its original configuration

## ADDED Requirements

### Requirement: Inline session creation resolves to a persisted agent

Existing CLI and HTTP inputs SHALL resolve to a persisted agent and retain their existing snapshot values, defaults, validation, and output shape. Inline session options SHALL affect the new snapshot without editing a previously stored agent. Normal implicit creation SHALL preserve the existing default agent identity.

#### Scenario: Inline configurations differ

- **WHEN** two sessions are created through the existing inline path with different prompts or backends
- **THEN** they retain their distinct values and keep the existing default agent identity

#### Scenario: The implicit agent has been archived

- **WHEN** a caller creates a session inline after the implicit agent is archived
- **THEN** creation uses a persisted active successor with the requested snapshot values
- **AND** the archived agent and its existing session references are preserved

### Requirement: Existing sessions acquire durable agent references

Migration SHALL create agent records and references transactionally while retaining recoverable agent IDs, individual session snapshots, session metadata, messages, and turn records. It SHALL use the existing verified versioned backup policy and preserve previously recorded authorship.

#### Scenario: Different snapshots share a legacy agent ID

- **WHEN** a database contains sessions with the same legacy agent ID and different settings
- **THEN** each references the same agent record and retains its own original settings
- **AND** list filtering and stored message authors still use their existing IDs

#### Scenario: Legacy data has no known model or agent

- **WHEN** an older session has no recorded model or no recoverable agent identity
- **THEN** migration retains backend-default model behavior and supplies an internal reference where needed
- **AND** unknown historical authors remain unknown

#### Scenario: Upgrade fails

- **WHEN** backup verification or the agent migration fails
- **THEN** opening fails with the pre-upgrade schema version and data intact
- **AND** any existing backup is preserved
