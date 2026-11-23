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

### Requirement: Managed Skill names are checked atomically

Managed create and rename operations SHALL trim leading and trailing whitespace and compare names globally with case sensitivity. A conflicting name SHALL reject the write atomically. Internal whitespace SHALL remain significant. Existing duplicate records SHALL remain readable and editable when their comparison name is unchanged, and session snapshots SHALL retain their original values.

#### Scenario: Concurrent creates conflict
- **WHEN** two managed creates request the same unused comparison name concurrently
- **THEN** exactly one succeeds and the other reports a name conflict

#### Scenario: Trimming follows Python strip semantics
- **WHEN** a managed write supplies a name with surrounding whitespace
- **THEN** trimming removes surrounding characters in U+0009–U+000D, U+001C–U+0020, U+0085, U+00A0, U+1680, U+2000–U+200A, U+2028–U+2029, U+202F, U+205F, and U+3000
- **AND** the trimmed value is stored, and an empty result is invalid

#### Scenario: Case and internal whitespace remain significant
- **WHEN** names differ by case or internal whitespace after trimming
- **THEN** they are distinct comparison names

#### Scenario: Preserve existing duplicates
- **WHEN** legacy Skills share a comparison name and one is edited without changing that comparison name
- **THEN** the edit succeeds and all existing identities and captured session values are preserved

### Requirement: Skill deletion preserves attachment integrity

Deleting a Skill SHALL conflict while any durable agent references it, including an archived agent. Deleting a detached Skill SHALL preserve existing session captures. Attachment validation, attachment updates, deletion, and session creation SHALL prevent dangling references under concurrent operations.

#### Scenario: Delete races with attachment
- **WHEN** attachment races with deletion of the same skill
- **THEN** attachment commits and deletion conflicts, or deletion commits and attachment fails for the unknown skill
- **AND** no partial agent edit or dangling reference is stored

#### Scenario: Delete after detachment
- **WHEN** all agents have detached a skill and it is deleted
- **THEN** the live record disappears and existing session captures remain intact
