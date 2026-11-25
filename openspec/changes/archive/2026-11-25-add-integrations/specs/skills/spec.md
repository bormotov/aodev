# Skills Spec Delta

## ADDED Requirements

### Requirement: Integration instructions are editable as managed Skills

Instructions saved from Integrations SHALL be stored in a managed Skill available through the ordinary Skills list and editor. Edits to the record from either page SHALL be visible from both pages when reopened.

#### Scenario: An operator edits integration instructions from Skills

- **WHEN** an operator edits the managed Skill body from Skills and reopens the linked integration
- **THEN** the integration editor shows the updated body and the next eligible turn can load it

#### Scenario: A Skill is used by several consumers

- **WHEN** an operator edits a linked Skill body from Integrations and the same record is used by other agents or integrations
- **THEN** all consumers of the record see the updated body when they next resolve it

## MODIFIED Requirements

### Requirement: Skill deletion preserves attachment integrity

Deleting a Skill SHALL conflict while any durable agent references it, including an archived agent, or any integration settings reference it. Deleting a detached Skill SHALL preserve existing session captures. Attachment validation, attachment updates, deletion, and session creation SHALL prevent dangling references under concurrent operations.

#### Scenario: Delete races with attachment

- **WHEN** deletion races with an agent or integration attaching the same Skill
- **THEN** attachment commits and deletion conflicts, or deletion commits and attachment fails for the unknown skill
- **AND** no partial edit or dangling reference is stored

#### Scenario: Delete after detachment

- **WHEN** all agents and integrations have detached a Skill and it is deleted
- **THEN** the live record disappears and existing session captures remain intact
