# Spec Delta

## MODIFIED Requirements

### Requirement: Skills have durable reusable instruction content

The system SHALL persist each managed global Skill with an opaque ID, name, description stating when it applies, Markdown instruction body, and optional project label. The project label SHALL be reserved metadata and MUST NOT affect skill selection or execution.

#### Scenario: Skill survives reopening
- **WHEN** a skill is created and the store is closed and reopened
- **THEN** reading the skill returns the same ID, name, description, body, and project label

#### Scenario: Project label does not scope a skill
- **WHEN** a skill has a project label
- **THEN** the label is stored as metadata and does not filter where the skill can be attached or used

## ADDED Requirements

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
