# Spec Delta

## ADDED Requirements

### Requirement: Agents retain a memory save override

A supporting server SHALL advertise `agent-memory-save-events` and expose nullable boolean `memory_save_on_events` through authenticated Agent create, read, list, and patch operations. Null SHALL inherit the system default and booleans SHALL override it. Create omission and preexisting records SHALL inherit, and patch omission SHALL preserve the saved setting. Other types SHALL be rejected atomically.

#### Scenario: An agent changes from explicit to inherited

- **WHEN** an operator creates an agent with the override set to true and then patches it to null
- **THEN** Agent read and list return null for that agent
- **AND** the next turn resolves the override from the system default

#### Scenario: An unrelated patch or process restart preserves the override

- **WHEN** an agent with a false override receives a patch that omits the field and the store is reopened
- **THEN** the Agent read still returns false

#### Scenario: A malformed override is rejected

- **WHEN** an Agent patch supplies a string or number for the override alongside a valid edit
- **THEN** the request is rejected and the agent is unchanged

#### Scenario: An agent is edited during a turn

- **WHEN** the override changes after a turn has captured its agent settings
- **THEN** the save boundary associated with that turn uses the captured override
- **AND** the next turn uses the updated override
