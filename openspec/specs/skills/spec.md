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

### Requirement: Disk Skills follow OpenCode local discovery conventions

Disk discovery SHALL use the local OpenCode Skill source directories and Markdown layouts within the eligible workspace and project scopes. Disk Skills SHALL be read live and SHALL be read-only through Skill operations. Managed operations SHALL continue to edit global store records.

#### Scenario: Local Skill layouts are recognized

- **WHEN** a local source contains a root-level Markdown Skill or a nested `SKILL.md` in a Skill directory
- **THEN** discovery reads the frontmatter metadata and the Markdown instruction body from that file

#### Scenario: A disk candidate is invalid or inaccessible

- **WHEN** a candidate cannot be safely read or parsed
- **THEN** discovery skips it, continues finding other Skills, and permits valid lower-layer definitions to resolve

### Requirement: Disk Skill discovery results are logged

For each valid disk Skill candidate, discovery SHALL emit one single-line `INFO` record. It MUST NOT log Skill descriptions, bodies, or raw frontmatter.

#### Scenario: A discovered disk Skill is logged

- **WHEN** discovery safely reads and parses a valid disk Skill candidate
- **THEN** it emits exactly one single-line `INFO` record with the full canonical absolute file path, opaque Skill ID, normalized name, scope origin, and source layout directory
- **AND** the record does not contain the description, instruction body, or raw frontmatter
- **AND** a valid candidate is logged even when it is unattached or shadowed by another definition

### Requirement: Skill names resolve by locality

The system SHALL compare Skill names case-sensitively after trimming surrounding whitespace. For each attached name it SHALL prefer the active project definition, then the active workspace definition, then the global definition. It SHALL return at most one effective definition for each name.

#### Scenario: All three layers define the same name

- **WHEN** the attached name exists in the global store, active workspace, and active project
- **THEN** the project definition is effective

#### Scenario: A local definition is removed

- **WHEN** the winning project definition disappears before the next turn
- **THEN** the next turn uses the workspace definition if present and otherwise uses the global definition if present

### Requirement: Effective Skills carry origin and description

An effective Skill SHALL supply its name, description, and origin of `global`, `workspace`, or `project` for display.

#### Scenario: Workspace Skill overrides a managed Skill

- **WHEN** a workspace definition wins over a global definition
- **THEN** the metadata carries the workspace origin and the workspace definition's description
