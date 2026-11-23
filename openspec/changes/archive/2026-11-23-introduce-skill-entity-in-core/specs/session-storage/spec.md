# Spec Delta

## MODIFIED Requirements

### Requirement: Create stores an immutable agent snapshot

A session SHALL reference a stored agent by opaque ID and keep the configuration resolved at
session creation as an immutable snapshot. The snapshot SHALL retain the agent name, backend ID,
model reference or backend-default selection, system prompt, effective step limit, and the complete
captured data for every attached skill: opaque skill ID, name, apply description, Markdown body,
and optional project label. Resolving an active agent and storing its reference and snapshot SHALL
be atomic.

#### Scenario: Create returns a session carrying the agent snapshot

- **WHEN** a store creates a session with an agent configuration and a title
- **THEN** the returned session carries the agent ID, resolved snapshot, and stored title
- **AND** the snapshot contains the complete data for each skill attached at creation

#### Scenario: Continued session uses the stored snapshot

- **WHEN** a session is created and later continued after its agent is edited or archived
- **THEN** the continuation runs with the agent configuration captured at creation, subject to
  existing turn overrides
- **AND** it retains the captured skill data even if a skill is later edited or detached

#### Scenario: A later session sees agent edits

- **WHEN** a new session selects the same active agent after an edit
- **THEN** the new snapshot contains the edited configuration and the same agent ID
- **AND** the earlier snapshot retains its original configuration

#### Scenario: Attached skill changes after session creation

- **WHEN** an attached skill's name, description, body, or project label is changed after a session
  is created
- **THEN** the existing session continues to expose the captured skill data
- **AND** a subsequently created session captures the updated skill data
