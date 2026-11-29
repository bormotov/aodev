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

Disk discovery SHALL use the local OpenCode Skill source directories and Markdown layouts within configured built-in Skill directories and eligible workspace and project scopes. Disk Skills SHALL be read live and SHALL be read-only through Skill CRUD operations. Managed CRUD operations SHALL continue to edit global store records. The dedicated installation flow SHALL write only confirmed installs in the eligible workspace destination.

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

The system SHALL compare Skill names case-sensitively after trimming surrounding whitespace. Among definitions selected by attached references and visible in the active context, it SHALL prefer the active project definition, then the active workspace definition, then the global definition, and finally the built-in definition. It SHALL return at most one effective definition per name, in the order of the earliest attachment that contributes an eligible match for that name.

#### Scenario: All three layers define the same name

- **WHEN** the global, active workspace, and active project definitions of the name are attached
- **THEN** only the project definition is effective for that name, regardless of reference order

#### Scenario: A local definition is removed

- **WHEN** the winning project definition disappears before the next turn and the workspace and global definitions are attached
- **THEN** the next turn uses the workspace definition if present and otherwise uses the global definition if present

#### Scenario: A local definition is unattached

- **WHEN** only a qualified global reference is attached and the active project has a namesake
- **THEN** the global definition is effective

#### Scenario: All four layers define the same name

- **WHEN** a compatible legacy name selector or a set of qualified attachments makes all four definitions eligible
- **THEN** the first available definition wins in project, workspace, global, built-in order

#### Scenario: Only the built-in definition is attached

- **WHEN** an agent attaches only a qualified built-in reference and user definitions share its name
- **THEN** the built-in definition is effective

### Requirement: Effective Skills carry origin and description

An effective Skill SHALL supply its name, description, and origin of `global`, `workspace`, `project`, or `built-in` for display.

#### Scenario: Workspace Skill overrides a managed Skill

- **WHEN** a workspace definition wins over a global definition
- **THEN** the metadata carries the workspace origin and the workspace definition's description

#### Scenario: A built-in Skill is effective

- **WHEN** the system resolves a built-in definition for a turn
- **THEN** its metadata carries the built-in origin and the discovered description

### Requirement: The regular server discovers configured disk Skills at startup

Before serving requests, the regular server SHALL scan the effective `[workspace].root`, all roots in `[disk_skills].workspace_roots`, `[disk_skills].project_roots`, and `[disk_skills].built_in_roots`, and eligible directories of stored projects. The optional workspace and project lists SHALL contain absolute paths and default to empty. Discovery SHALL apply the existing directory trust, containment, file layout and parsing rules to each root.

#### Scenario: Effective configuration supplies several roots

- **WHEN** the effective configuration includes a default workspace, additional workspace roots, project roots, and built-in roots
- **THEN** startup checks `.claude/skills`, `.agents/skills`, and `.opencode/skills` in each role and root
- **AND** repeated references to the same canonical root within the same role are scanned once

#### Scenario: Startup has no configured roots

- **WHEN** neither the default workspace nor any disk Skill directories are configured, including the application-supplied built-in entry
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

The startup catalog SHALL include each valid discovered definition with its origin and source. Definitions that share a name SHALL remain visible as individual entries. The catalog SHALL retain startup discovery until restart with changes from confirmed workspace installations applied to their affected entries. Turn resolution SHALL continue to read live definitions from the active scope, with managed global and built-in fallback.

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

Qualified paths SHALL contain an encoded name and zero, one, or two opaque scope ID segments for global, workspace, and project Skills respectively. Built-in Skills SHALL use the reserved `/!/<encoded-name>` form. Workspace and project segments SHALL identify the eligible context. Paths SHALL be canonical and SHALL exclude host filesystem paths. More than one disk source can provide the same qualified reference within a scope, using the existing live source precedence.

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

#### Scenario: A built-in Skill and a global Skill share a name

- **WHEN** a built-in definition and a managed global record have the same comparison name
- **THEN** their qualified references are distinct
- **AND** relocating the built-in Skill directory or changing a definition's content while keeping its name preserves its qualified reference

### Requirement: Configuration supplies built-in Skill directories

Regular server and CLI execution SHALL read the ordered built-in Skill directory list from effective configuration. Application defaults SHALL supply the installed content directory independently of the working directory. Missing or unreadable sources SHALL allow discovery to continue. If several configured directories define a name, the first eligible directory SHALL supply its built-in definition.

#### Scenario: The application content directory moves

- **WHEN** the application is launched from a new installation location
- **THEN** built-in discovery uses the configured installed content location independently of the launch directory

#### Scenario: A source is omitted or unavailable

- **WHEN** an effective configuration supplies an empty list or a configured directory becomes unavailable
- **THEN** only the remaining eligible sources contribute built-in definitions

### Requirement: Application updates preserve user Skill data

Built-in content SHALL be read from the installation files. Loading or updating the application SHALL leave managed Skill records, workspace and project Skill files, and saved attachments intact. Built-in directories SHALL be read-only through Skill management and SHALL be ineligible as installation targets.

#### Scenario: A release revises or removes a built-in definition

- **WHEN** an updated application starts with revised built-in files
- **THEN** the catalogs and subsequent turns use the revised content under the same qualified reference if its name is unchanged
- **AND** a removed definition's reference remains saved and can resolve again if the definition returns
- **AND** same-name user definitions and their attachments remain available

### Requirement: Installed Skills keep their source provenance

Managed and workspace installations SHALL retain the source link and immutable commit across restart. Ordinary authoring SHALL continue to support Skills without import provenance. Provenance SHALL identify the last confirmed import and MUST NOT trigger automatic updates.

#### Scenario: Origin survives restart and manual edits
- **WHEN** an installed Skill is read after restart or an ordinary manual edit to its instructions
- **THEN** displayed import provenance still identifies the last confirmed source revision

### Requirement: Eligible turns offer built-in guidance for asking the user

When `ask_user` is callable and a built-in `asking-the-user` Skill is available from the configured roots, the turn SHALL offer it through the normal on-demand Skill mechanism without requiring a saved attachment. An already effective same-name Skill SHALL take precedence. Automatic inclusion SHALL be scoped to the turn.

#### Scenario: Clean installation or upgrade

- **WHEN** an eligible turn starts on a clean installation or an upgraded installation using the default built-in root, and the agent has no effective namesake
- **THEN** the model sees the built-in Skill's description and can load its body
- **AND** saved agent and session Skill references retain their existing values

#### Scenario: The tool is unavailable for this turn

- **WHEN** the current turn lacks a usable input adapter or checkpoint path, or the selected backend uses native or no-tool execution
- **THEN** the runtime does not automatically offer the built-in guide, even if the server advertises user input

#### Scenario: A namesake is already effective

- **WHEN** an eligible turn already has an effective Skill named `asking-the-user`
- **THEN** the model sees one entry and can load the existing effective definition

#### Scenario: The configured roots omit the guide

- **WHEN** none of the effective built-in roots supplies the guide
- **THEN** an eligible turn continues with its existing Skill set

### Requirement: The guide teaches when to ask and how to write questions

The bundled Skill SHALL be short and written in English. Its description SHALL state when to load it. The body SHALL teach judgment about interrupting the user, composing questions, and continuing after dismissal or without a user. The tool description remains the source for call mechanics.

#### Scenario: Evidence can settle the ambiguity

- **WHEN** the guide addresses ambiguity that could be settled from the user's prior statements, available files, memory, or system state
- **THEN** it directs the model to consult that evidence first
- **AND** it advises asking only when unresolved uncertainty materially changes the result
- **AND** it rules out trivial confirmations, repeated questions for information already given, and requests for secrets

#### Scenario: Several material decisions need the user's input

- **WHEN** the guide addresses questions worth asking
- **THEN** it directs the model to group related questions in one call and make each understandable on its own even after a delay
- **AND** it calls for a few short, distinct options with the recommendation first and explains that the built-in free-text path makes an explicit “Other” option unnecessary

#### Scenario: No answer will be supplied

- **WHEN** the guide addresses dismissal or work without a user who can answer
- **THEN** it advises proceeding after dismissal with a stated assumption when viable, or stopping if the missing decision blocks meaningful progress
- **AND** it advises making a decision independently from available evidence when no user is available
