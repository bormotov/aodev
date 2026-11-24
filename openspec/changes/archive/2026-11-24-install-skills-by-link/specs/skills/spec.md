# Spec Delta

## MODIFIED Requirements

### Requirement: Skill content is instruction data only

A Skill SHALL consist of descriptive text and a Markdown body and can include imported reference files containing text. All installed content SHALL remain instruction or reference data. A Skill MUST NOT carry executable scripts or register tools.

#### Scenario: Skill body contains instructions
- **WHEN** an agent uses a skill
- **THEN** the skill body is treated as instruction text and does not introduce an executable capability or tool

#### Scenario: A Skill includes imported text
- **WHEN** the system stores an installed Skill with text companions
- **THEN** the files are retained as reference data and introduce no executable capability

### Requirement: Disk Skills follow OpenCode local discovery conventions

Disk discovery SHALL use the local OpenCode Skill source directories and Markdown layouts within the eligible workspace and project scopes. Disk Skills SHALL be read live and SHALL be read-only through Skill CRUD operations. Managed CRUD operations SHALL continue to edit global store records. The dedicated installation flow SHALL write only confirmed installs in the eligible workspace destination.

#### Scenario: Local Skill layouts are recognized

- **WHEN** a local source contains a root-level Markdown Skill or a nested `SKILL.md` in a Skill directory
- **THEN** discovery reads the frontmatter metadata and the Markdown instruction body from that file

#### Scenario: A disk candidate is invalid or inaccessible

- **WHEN** a candidate cannot be safely read or parsed
- **THEN** discovery skips it, continues finding other Skills, and permits valid lower-layer definitions to resolve

#### Scenario: A confirmed workspace installation

- **WHEN** an installation is confirmed for the eligible workspace
- **THEN** the installed entry uses a discoverable Skill package layout and remains read-only through ordinary Skill CRUD

### Requirement: Startup discovery supplies a read-only snapshot

The startup catalog SHALL include each valid discovered definition with its origin and source. Definitions that share a name SHALL remain visible as individual entries. The catalog SHALL retain startup discovery until restart with changes from confirmed workspace installations applied to their affected entries. Turn resolution SHALL continue to read live definitions using only the active scope and managed fallback.

#### Scenario: An inactive or shadowed definition is discovered

- **WHEN** two definitions share a name across sources or roots
- **THEN** the startup catalog lists both
- **AND** an attached name in a turn resolves using the existing source and scope precedence

#### Scenario: A disk file changes between turns

- **WHEN** a Skill in the active context is edited or removed outside the installation flow after startup
- **THEN** the next turn uses the live definition or the existing fallback
- **AND** the startup catalog retains the result from startup or the last confirmed install until the server restarts

#### Scenario: The installer publishes a workspace Skill

- **WHEN** the system confirms a workspace Skill installation
- **THEN** the catalog shows the committed definition and accepts its qualified reference for a new attachment immediately
- **AND** a replacement removes the superseded catalog entry and keeps the existing qualified workspace reference usable

## ADDED Requirements

### Requirement: Installed Skills keep their source provenance

Managed and workspace installations SHALL retain the source link and immutable commit across restart. Ordinary authoring SHALL continue to support Skills without import provenance. Provenance SHALL identify the last confirmed import and MUST NOT trigger automatic updates.

#### Scenario: Origin survives restart and manual edits
- **WHEN** an installed Skill is read after restart or an ordinary manual edit to its instructions
- **THEN** displayed import provenance still identifies the last confirmed source revision
