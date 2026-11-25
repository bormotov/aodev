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

A Skill SHALL consist of descriptive text and a Markdown body and can include imported reference files containing text. All installed content SHALL remain instruction or reference data. A Skill MUST NOT carry executable scripts or register tools.

#### Scenario: Skill body contains instructions
- **WHEN** an agent uses a skill
- **THEN** the skill body is treated as instruction text and does not introduce an executable capability or tool

#### Scenario: A Skill includes imported text
- **WHEN** the system stores an installed Skill with text companions
- **THEN** the files are retained as reference data and introduce no executable capability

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

Deleting a Skill SHALL conflict while any durable agent references it, including an archived agent, or any integration settings reference it. Deleting a detached Skill SHALL preserve existing session captures. Attachment validation, attachment updates, deletion, and session creation SHALL prevent dangling references under concurrent operations.

#### Scenario: Delete races with attachment
- **WHEN** deletion races with an agent or integration attaching the same Skill
- **THEN** attachment commits and deletion conflicts, or deletion commits and attachment fails for the unknown skill
- **AND** no partial edit or dangling reference is stored

#### Scenario: Delete after detachment
- **WHEN** all agents and integrations have detached a Skill and it is deleted
- **THEN** the live record disappears and existing session captures remain intact

### Requirement: Integration instructions are editable as managed Skills

Instructions saved from Integrations SHALL be stored in a managed Skill available through the ordinary Skills list and editor. Edits to the record from either page SHALL be visible from both pages when reopened.

#### Scenario: An operator edits integration instructions from Skills

- **WHEN** an operator edits the managed Skill body from Skills and reopens the linked integration
- **THEN** the integration editor shows the updated body and the next eligible turn can load it

#### Scenario: A Skill is used by several consumers

- **WHEN** an operator edits a linked Skill body from Integrations and the same record is used by other agents or integrations
- **THEN** all consumers of the record see the updated body when they next resolve it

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

### Requirement: Disk Skill discovery results are logged

For each valid disk Skill candidate, discovery SHALL emit one single-line `INFO` record. It MUST NOT log Skill descriptions, bodies, or raw frontmatter.

#### Scenario: A discovered disk Skill is logged

- **WHEN** discovery safely reads and parses a valid disk Skill candidate
- **THEN** it emits exactly one single-line `INFO` record with the full canonical absolute file path, opaque Skill ID, normalized name, scope origin, and source layout directory
- **AND** the record does not contain the description, instruction body, or raw frontmatter
- **AND** a valid candidate is logged even when it is unattached or shadowed by another definition

### Requirement: Skill names resolve by locality

The system SHALL compare Skill names case-sensitively after trimming surrounding whitespace. Among definitions selected by attached references and visible in the active context, it SHALL prefer the active project definition, then the active workspace definition, then the global definition. It SHALL return at most one effective definition per name, in the order of the earliest attachment that contributes an eligible match for that name.

#### Scenario: All three layers define the same name

- **WHEN** the global, active workspace, and active project definitions of the name are attached
- **THEN** only the project definition is effective for that name, regardless of reference order

#### Scenario: A local definition is removed

- **WHEN** the winning project definition disappears before the next turn and the workspace and global definitions are attached
- **THEN** the next turn uses the workspace definition if present and otherwise uses the global definition if present

#### Scenario: A local definition is unattached

- **WHEN** only a qualified global reference is attached and the active project has a namesake
- **THEN** the global definition is effective

### Requirement: Effective Skills carry origin and description

An effective Skill SHALL supply its name, description, and origin of `global`, `workspace`, or `project` for display.

#### Scenario: Workspace Skill overrides a managed Skill

- **WHEN** a workspace definition wins over a global definition
- **THEN** the metadata carries the workspace origin and the workspace definition's description

### Requirement: The regular server discovers configured disk Skills at startup

Before serving requests, the regular server SHALL scan the effective `[workspace].root`, all roots in `[disk_skills].workspace_roots` and `[disk_skills].project_roots`, and eligible directories of stored projects. The optional configuration lists SHALL contain absolute paths and default to empty. Discovery SHALL apply the existing directory trust, containment, file layout and parsing rules to each root.

#### Scenario: Effective configuration supplies several roots

- **WHEN** the effective configuration includes a default workspace, additional workspace roots, and project roots
- **THEN** startup checks `.claude/skills`, `.agents/skills`, and `.opencode/skills` in each role and root
- **AND** repeated references to the same canonical root within the same role are scanned once

#### Scenario: Startup has no configured roots

- **WHEN** neither the default workspace nor any catalog roots are configured
- **THEN** the catalog is empty and the server makes no implicit search from the working directory

#### Scenario: Conformance startup

- **WHEN** the Python server starts in conformance mode
- **THEN** it performs no disk Skill catalog scan

#### Scenario: A stored project supplies a directory

- **WHEN** a stored project has an eligible directory in a known workspace
- **THEN** startup catalogs the discovered Skills with qualified references for that workspace and project
- **AND** a matching configured project root shares the scan and existing qualified references continue to select the same definitions

#### Scenario: Attachment visibility follows the owning workspace

- **WHEN** startup discovers Skills from stored projects in different workspaces
- **THEN** a workspace-bound agent can attach project Skills from its own workspace only
- **AND** a global agent can attach project Skills from all discovered workspaces

### Requirement: Disk Skill startup reports every search location

The regular server SHALL emit one single-line `INFO` summary per startup search location with the root role, absolute root and location, scan outcome, and valid-candidate count. Inaccessible or rejected paths and traversal failures SHALL be reported with a safe outcome and discovery SHALL continue in other locations.

#### Scenario: Populated, empty and absent locations

- **WHEN** startup finds two valid definitions in one source, no valid definitions in an existing second source, and no third source directory
- **THEN** it logs three location summaries with counts of two, zero, and zero and distinct populated, empty, and missing outcomes
- **AND** it emits the existing candidate records without descriptions, instruction bodies, or raw frontmatter

#### Scenario: A source cannot be completely searched

- **WHEN** a source is inaccessible, escapes its trusted root, or traversal fails partway
- **THEN** its summary identifies the unavailable or partial scan outcome and counts any valid definitions actually collected
- **AND** other sources are still checked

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

### Requirement: Skill attachment paths identify a scope and name

Qualified paths SHALL contain an encoded name and zero, one, or two opaque scope ID segments for global, workspace, and project Skills respectively. Workspace and project segments SHALL identify the eligible context. Paths SHALL be canonical and SHALL exclude host filesystem paths. More than one disk source can provide the same qualified reference within a scope, using the existing live source precedence.

#### Scenario: Labels collide or change

- **WHEN** workspaces have the same display label or a workspace label changes without changing its ID
- **THEN** the distinct IDs give the workspaces distinct paths and relabelling preserves those paths

#### Scenario: A name contains delimiters

- **WHEN** the normalized name contains spaces, Unicode, a slash, or a literal percent sign
- **THEN** canonical segment encoding preserves the name and the slash does not change the scope depth

#### Scenario: Two disk sources provide the same Skill

- **WHEN** two valid files in the same scope define the same name
- **THEN** both remain visible in the catalog with the same reference and the existing live source order chooses the definition

#### Scenario: Historical managed names collide

- **WHEN** multiple existing managed records have the same normalized name
- **THEN** each has a distinct qualified reference and retains its opaque resource ID

### Requirement: Installed Skills keep their source provenance

Managed and workspace installations SHALL retain the source link and immutable commit across restart. Ordinary authoring SHALL continue to support Skills without import provenance. Provenance SHALL identify the last confirmed import and MUST NOT trigger automatic updates.

#### Scenario: Origin survives restart and manual edits
- **WHEN** an installed Skill is read after restart or an ordinary manual edit to its instructions
- **THEN** displayed import provenance still identifies the last confirmed source revision
