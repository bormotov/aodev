# Agents spec delta

## Purpose

Provides persistent agent identity and configuration that sessions can reference and that later agent features can extend.

## ADDED Requirements

### Requirement: Agents have durable identity and configuration

The domain SHALL support creating, reading, and updating agent records with an opaque ID, name, backend ID, model reference, system prompt, and optional project label. The ID SHALL remain stable through edits. The project label SHALL be stored without affecting resolution or execution.

#### Scenario: Agent is edited and reopened

- **WHEN** an agent's configuration is edited and the persistent store is reopened
- **THEN** reading the agent by its original ID returns the edited values, including any project label

#### Scenario: Backend supplies the model

- **WHEN** the backend does not expose a model choice or a legacy configuration has no recorded model
- **THEN** the model reference can represent use of the backend's default

### Requirement: Referenced agents can be archived

The store SHALL support archival and SHALL reject hard deletion while any session references the agent, including after archival. An archived agent SHALL remain readable by ID and unavailable for new sessions that explicitly select it. The store SHALL allow deletion when no session references the agent.

#### Scenario: Archived agent remains attached

- **WHEN** a referenced agent is archived and deletion is attempted
- **THEN** deletion reports a conflict, the agent remains readable as archived, and its existing sessions can still resume

#### Scenario: Archive and session creation race

- **WHEN** archival races with creation of a session that explicitly selects the agent
- **THEN** either the session commits before archival or creation fails without storing a session

#### Scenario: Delete and session creation race

- **WHEN** hard deletion races with creation of a session that explicitly selects the agent
- **THEN** either the session commits and deletion conflicts, or deletion commits and creation fails
