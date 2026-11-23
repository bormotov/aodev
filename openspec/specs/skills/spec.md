# skills Specification

## Purpose

Skills are reusable, persistent instruction records that agents can include in their captured configuration and present to a model on demand.

## Requirements

### Requirement: Skills have durable reusable instruction content

The system SHALL persist each skill with an opaque ID, name, description stating when it applies, Markdown instruction body, and optional project label. The project label SHALL be reserved metadata and MUST NOT affect skill selection or execution.

#### Scenario: Skill survives reopening
- **WHEN** a skill is created and the store is closed and reopened
- **THEN** reading the skill returns the same ID, name, description, body, and project label

#### Scenario: Project label does not scope a skill
- **WHEN** a skill has a project label
- **THEN** the label is stored as metadata and does not filter where the skill can be attached or used

### Requirement: Skill content is instruction data only

A skill SHALL consist of descriptive text and a Markdown body; it MUST NOT carry executable scripts or register tools.

#### Scenario: Skill body contains instructions
- **WHEN** an agent uses a skill
- **THEN** the skill body is treated as instruction text and does not introduce an executable capability or tool
