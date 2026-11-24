# Spec Delta

## MODIFIED Requirements

### Requirement: Agent resources expose and replace skill attachments

On implementations advertising skills, Agent responses SHALL include ordered unique `skill_ids` for managed records referenced by the agent. Without `skill_refs`, Agent create SHALL accept `skill_ids` defaulting to an empty array. Legacy Agent PATCH SHALL preserve omitted attachments and replace the managed subset when supplied, with an empty array detaching all managed references. Null and duplicate IDs SHALL return `400 validation_error`. An unknown attached ID SHALL return `404 skill_not_found`. Validation and writing SHALL be atomic.

#### Scenario: Attach and detach
- **WHEN** a client creates an agent with multiple skill IDs and later patches skill_ids to an empty array
- **THEN** responses report the managed attachments in supplied order followed by no managed attachments

#### Scenario: Invalid attachment leaves all fields intact
- **WHEN** an agent patch changes its name and supplies an unknown skill ID
- **THEN** it returns `404 skill_not_found` and preserves the name and attachments

#### Scenario: Archived agent remains protected
- **WHEN** a client changes attachments on an archived agent
- **THEN** the existing `409 agent_archived` behavior applies

#### Scenario: Legacy editing a mixed list
- **WHEN** a legacy client replaces skill_ids on an agent with managed and disk attachments
- **THEN** the returned managed ID projection matches the submitted order, compatible behavior is retained for retained managed IDs, and disk and bare-name references keep their relative order

### Requirement: Disk Skill catalog entries are isolated from managed operations

Managed Skill CRUD and legacy managed attachments SHALL address only managed Skill records. A catalog ID SHALL identify a read-only entry on the disk catalog surface. Qualified agent attachment paths SHALL allow disk selections through `skill_refs`.

#### Scenario: A disk Skill and a managed Skill share a name

- **WHEN** a disk Skill shares its name with a managed Skill
- **THEN** the disk definition appears in the disk catalog and the managed record appears in the managed list

#### Scenario: A catalog ID is sent to a managed operation

- **WHEN** a client submits a disk catalog ID to managed Skill lookup, update, deletion, or managed attachment by ID
- **THEN** the operation returns the existing `404 skill_not_found` response and leaves the disk file and managed state intact

## ADDED Requirements

### Requirement: The API exposes qualified Skill attachments

Implementations supporting qualified attachments SHALL advertise `skill-references` alongside `skills`. On those implementations, Agent responses SHALL expose ordered unique `skill_refs`. Managed Skill responses SHALL expose their canonical `skill_ref`. Disk catalog entries SHALL expose `skill_ref` when the workspace and optional project can be identified. Existing opaque IDs SHALL retain their resource semantics.

#### Scenario: The catalog cannot attribute a project to a workspace

- **WHEN** the server lists a project definition whose workspace cannot be established
- **THEN** the entry remains readable and omits `skill_ref`

#### Scenario: Existing selections round-trip

- **WHEN** a client reads an agent with migrated attachments and submits its returned `skill_refs`
- **THEN** the attachment order and selection behavior are preserved

### Requirement: Qualified attachment writes validate and replace the full list

Agent POST and PATCH SHALL accept `skill_refs`. Omitting both attachment fields SHALL preserve attachments on PATCH and give an empty list on POST. A supplied `skill_refs` array SHALL replace the full list, including clearing it with an empty array. The API SHALL validate the resulting agent and attachments atomically.

#### Scenario: Malformed or ambiguous input

- **WHEN** a write supplies noncanonical paths, duplicate references, null, both attachment fields, or an out-of-scope reference
- **THEN** it returns `400 validation_error` with the applicable field location and changes no fields

#### Scenario: Reference availability changes

- **WHEN** a client newly attaches an unknown path or newly submits an emitted-only legacy selector
- **THEN** a well-formed unknown path returns `404 skill_not_found` and a newly introduced legacy selector returns `400 validation_error`
- **AND** a previously saved reference remains retainable in an otherwise valid edit even when its source is no longer discoverable
