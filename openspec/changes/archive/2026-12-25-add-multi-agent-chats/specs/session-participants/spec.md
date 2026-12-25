# Spec Delta

## MODIFIED Requirements

### Requirement: Fixed session membership
Each session SHALL have exactly one user and one to four agent participants in fixed creation order, with no later membership changes. Each SHALL have a stable opaque ID unique within the session and a kind of `user` or `agent`. Each agent participant SHALL reference its own stored agent. Membership SHALL confer no new permissions.

#### Scenario: Reconfigure an agent
- **WHEN** the agent is renamed, edited or archived after session creation
- **THEN** all participant IDs and references remain unchanged

#### Scenario: Start an executor
- **WHEN** delegation starts a worker session
- **THEN** it has one user and exactly one agent and the executor is its agent
- **AND** human input remains unavailable there

#### Scenario: Fixed bounds
- **WHEN** creation specifies zero or five agents
- **THEN** no session is created
