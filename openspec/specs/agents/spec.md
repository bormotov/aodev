# Agents Specification

## Purpose

Provides persistent agent identity and configuration that sessions can reference and that later agent features can extend.

## Requirements

### Requirement: Agents have durable identity and configuration

The domain SHALL support creating, reading, and updating agent records with an opaque ID, name, backend ID, model reference, system prompt, optional project label, and a set of attached skill IDs. The ID SHALL remain stable through edits. The project label SHALL be stored without affecting resolution or execution. Skills SHALL be attachable to multiple agents, and each agent SHALL be able to reference multiple skills.

#### Scenario: Agent is edited and reopened

- **WHEN** an agent's configuration is edited and the persistent store is reopened
- **THEN** reading the agent by its original ID returns the edited values, including any project label and attached skills

#### Scenario: Backend supplies the model

- **WHEN** the backend does not expose a model choice or a legacy configuration has no recorded model
- **THEN** the model reference can represent use of the backend's default

#### Scenario: Skills are attached to multiple agents

- **WHEN** one skill is attached to more than one agent and an agent has multiple attached skills
- **THEN** each agent retains its own set of skill references and the skill remains available to each referencing agent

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

### Requirement: Agent records can be listed with cursor pagination

The store SHALL list agent records in ascending opaque ID order with a bounded page size and opaque continuation cursor. The listing SHALL include archived records and support continuation if a previously returned agent is updated or archived.

#### Scenario: An archived agent appears in the list
- **WHEN** an agent is archived and the agent listing is retrieved
- **THEN** the agent is returned with its archived state

#### Scenario: An update between pages preserves ordering
- **WHEN** an agent on the first page is renamed or archived before the next page is read
- **THEN** the next page starts after the last ID of the first page

### Requirement: Managed agent names are checked atomically

Creating an agent through managed operations or assigning a different active name SHALL conflict if another active agent has the same name after trimming surrounding whitespace. Name comparison SHALL be case-sensitive. The check and write SHALL be atomic. Existing names and implicit inline provisioning SHALL remain compatible with stored history.

#### Scenario: Two managed creates race for an active name
- **WHEN** two managed creates request the same currently unused name concurrently
- **THEN** one succeeds and the other reports a conflict

#### Scenario: Archival releases a name
- **WHEN** the only active agent with a name has been archived
- **THEN** a new agent can use that name and receives a different ID

#### Scenario: Existing agents carry the same legacy name
- **WHEN** existing records share a name and one is updated without changing its name
- **THEN** the update can proceed and both existing IDs are preserved
