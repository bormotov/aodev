# Spec Delta

## MODIFIED Requirements

### Requirement: Only explicitly attached Skill names are used

An agent SHALL retain one ordered list of Skill references. Each qualified reference SHALL select a definition by name and scope. Existing bare-name and managed-ID attachments SHALL retain their name-based lookup behavior. The managed-ID form SHALL continue to track the managed record's current name. An unresolved stored attachment SHALL remain attached and SHALL be omitted from the effective set until it resolves. A selected ready integration can also contribute its configured Skill to the effective set without adding an entry to the agent's direct Skill references. The built-in memory guide SHALL also be eligible for automatic inclusion under the agent-loop memory guidance requirement, without modifying the agent's stored references.

#### Scenario: Skill availability differs by project

- **WHEN** a reference selects a Skill in one project and the same agent is used in another project
- **THEN** the reference remains stored and is unavailable for that turn

#### Scenario: A visible Skill is unattached

- **WHEN** a valid Skill is visible and neither a qualified or compatible legacy attachment, a selected ready integration, nor the automatic memory guide rule contributes that Skill
- **THEN** the Skill is excluded from the effective set

#### Scenario: Existing attachments survive migration

- **WHEN** persisted agents with managed-ID and bare-name attachments are migrated
- **THEN** their effective Skill order and name-based overrides are preserved, including for unresolved names that may resolve later
- **AND** a managed-ID attachment continues to follow the managed record's current name

#### Scenario: Automatic inclusion preserves saved settings

- **WHEN** a new or existing agent receives the memory guide automatically
- **THEN** Agent reads still report only its saved Skill references
- **AND** its saved memory tool selection is preserved
