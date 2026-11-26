# Spec Delta

## ADDED Requirements

### Requirement: Built-in Skill catalog entries are opt-in

Servers supporting the built-in layer SHALL advertise `built-in-skills` alongside `disk-skills` and `skill-references`. The disk catalog and, where supported, the contextual catalog SHALL accept the optional boolean query parameter `include_built_in`, defaulting to false. Existing managed Skill operations SHALL address managed records only.

#### Scenario: An existing catalog client lists Skills

- **WHEN** a client omits the inclusion option or sets it to false
- **THEN** the catalog returns its existing entry variants without built-in entries

#### Scenario: An inclusion value is invalid

- **WHEN** a client sends an invalid boolean to a supporting catalog
- **THEN** the server returns `400 validation_error` identifying `include_built_in`

## MODIFIED Requirements

### Requirement: The API exposes a read-only disk Skill catalog

Implementations providing a disk Skill catalog SHALL advertise `disk-skills` in `getInfo` alongside `skills` and expose authenticated `GET /v1/disk-skills` (`listDiskSkills`). The operation SHALL return `{items, next_cursor}` using the shared limit bounds and cursor semantics, ordered by opaque ID.

#### Scenario: Supported catalog with results

- **WHEN** an authorized client lists the disk catalog
- **THEN** by default each item contains an opaque ID, name, description, workspace or project origin, an opaque scope ID, a scope label, the source layout, and the source-relative file path
- **AND** if more results exist, the cursor yields the next page without duplicate IDs
- **AND** the response omits server absolute paths, instruction bodies and raw frontmatter

#### Scenario: Empty catalog and older server

- **WHEN** a supporting server has no disk Skill entries
- **THEN** the operation returns an empty page
- **AND** a server without the catalog capability does not expose the operation

#### Scenario: Missing credentials

- **WHEN** authentication is enabled and a request to list disk Skills lacks valid credentials
- **THEN** the response is `401 unauthorized` with the existing bearer challenge

#### Scenario: Client requests built-in definitions

- **WHEN** an authorized client sets `include_built_in=true` on a supporting server
- **THEN** the page can include built-in entries alongside workspace and project entries, even when there is no active workspace
- **AND** built-in entries have origin `built-in`, the scope label `Built-in`, a qualified reference, the existing layout and relative path metadata, and no workspace or project scope ID
- **AND** the inclusion filter applies before pagination

### Requirement: The API exposes qualified Skill attachments

Implementations supporting qualified attachments SHALL advertise `skill-references` alongside `skills`. On those implementations, Agent responses SHALL expose ordered unique `skill_refs`. Managed Skill responses SHALL expose their canonical `skill_ref`. Disk catalog entries SHALL expose `skill_ref` for built-in entries and when the workspace and optional project can be identified. Existing opaque IDs SHALL retain their resource semantics.

#### Scenario: The catalog cannot attribute a project to a workspace

- **WHEN** the server lists a project definition whose workspace cannot be established
- **THEN** the entry remains readable and omits `skill_ref`

#### Scenario: Existing selections round-trip

- **WHEN** a client reads an agent with migrated attachments and submits its returned `skill_refs`
- **THEN** the attachment order and selection behavior are preserved

#### Scenario: Built-in attachment round-trips

- **WHEN** a client attaches an available built-in reference using `skill_refs`
- **THEN** Agent reads include the saved reference in order
- **AND** the built-in reference is absent from the managed `skill_ids` projection

### Requirement: The API exposes a contextual Skill catalog

Implementations offering contextual Skill discovery SHALL advertise `project-skill-catalog` alongside `projects`, `agents`, `skills` and `skill-references`. Authenticated `GET /v1/skill-catalog` (`listSkillCatalog`) SHALL expose a paginated list of metadata with IDs, names, descriptions, origin, scope labels and qualified references. Existing managed and disk Skill operations SHALL retain their current representations and behavior.

#### Scenario: List every visible scope

- **WHEN** a client lists the catalog without selectors or the built-in opt-in
- **THEN** it sees global managed definitions, the active workspace definitions, and eligible definitions of stored projects in that workspace
- **AND** entries report `origin` as `global`, `workspace` or `project`
- **AND** workspace and project entries carry their opaque scope ID and display label, with the current project name as the project label
- **AND** global entries have no scope ID and use the label `Global`

#### Scenario: Page through metadata

- **WHEN** a client lists a catalog with multiple definitions sharing a name
- **THEN** the definitions remain distinct and pages over an unchanged result have no skipped or duplicate entries
- **AND** the catalog uses the shared `{items, next_cursor}` envelope and limit bounds
- **AND** the catalog exposes metadata and canonical `skill_ref` values while omitting bodies, raw frontmatter and absolute paths

#### Scenario: Client requests built-in definitions in context

- **WHEN** an authorized client sets `include_built_in=true` on a supporting contextual catalog
- **THEN** it also includes built-in definitions with origin `built-in`, the scope label `Built-in`, their qualified reference, and no scope ID
- **AND** a valid project or agent selector retains built-in entries and applies its existing rules to other origins before pagination
