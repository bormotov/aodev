# Agents Spec Delta

## ADDED Requirements

### Requirement: Agents retain explicit integration selections

Agents on servers supporting integrations SHALL retain an ordered list of unique integration IDs in their durable configuration. Agent creation and updates SHALL reject unknown or duplicate IDs. Omission SHALL default to an empty list on create and preserve the current selection on update. An empty list SHALL clear the selection.

#### Scenario: An agent is migrated or created without a selection

- **WHEN** an existing agent is migrated or a client creates an agent without the new field
- **THEN** the agent has an empty integration selection and its existing behavior is preserved

#### Scenario: A selection is edited

- **WHEN** an operator changes an agent's selection and resumes an existing session for the agent
- **THEN** the next turn uses the changes and the selection survives reopening the store

#### Scenario: An agent update includes an invalid selection

- **WHEN** an update supplies an unknown or duplicate integration ID alongside another agent edit
- **THEN** the entire update is rejected and the prior agent configuration is preserved

## MODIFIED Requirements

### Requirement: Only explicitly attached Skill names are used

An agent SHALL retain one ordered list of Skill references. Each qualified reference SHALL select a definition by name and scope. Existing bare-name and managed-ID attachments SHALL retain their name-based lookup behavior. The managed-ID form SHALL continue to track the managed record's current name. An unresolved stored attachment SHALL remain attached and SHALL be omitted from the effective set until it resolves. A selected ready integration can also contribute its configured Skill to the effective set without adding an entry to the agent's direct Skill references.

#### Scenario: Skill availability differs by project

- **WHEN** a reference selects a Skill in one project and the same agent is used in another project
- **THEN** the reference remains stored and is unavailable for that turn

#### Scenario: A visible Skill is unattached

- **WHEN** a valid Skill is visible and neither a qualified or compatible legacy attachment nor a selected ready integration contributes that Skill
- **THEN** the Skill is excluded from the effective set

#### Scenario: Existing attachments survive migration

- **WHEN** persisted agents with managed-ID and bare-name attachments are migrated
- **THEN** their effective Skill order and name-based overrides are preserved, including for unresolved names that may resolve later
- **AND** a managed-ID attachment continues to follow the managed record's current name
