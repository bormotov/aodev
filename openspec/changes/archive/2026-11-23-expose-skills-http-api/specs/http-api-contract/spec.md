# Spec Delta

## ADDED Requirements

### Requirement: Skill resources are discoverable and protected

Implementations supporting Skill management SHALL advertise `skills` in `getInfo`. Skill operations SHALL use existing bearer authentication and node-agnostic opaque IDs. A Skill response SHALL contain `id`, `name`, `description`, Markdown `body`, and nullable `project_label`. The label SHALL remain reserved metadata.

#### Scenario: Authenticated access
- **WHEN** authentication is enabled and a client calls a Skill operation without valid credentials
- **THEN** it receives `401 unauthorized` with the existing bearer challenge

### Requirement: Skill operations expose a complete lifecycle

The API SHALL expose `POST /v1/skills` (`createSkill`), `GET /v1/skills` (`listSkills`), and `GET`, `PATCH`, and `DELETE /v1/skills/{skill_id}` (`getSkill`, `updateSkill`, `deleteSkill`). Create SHALL return `201` with a Skill and Location, read and update SHALL return `200` with a Skill, and delete SHALL return `204`. Updates SHALL use JSON merge patch and preserve the ID.

#### Scenario: Create, read, update, and delete
- **WHEN** a client creates a valid unattached skill, reads it, patches its body, and deletes it
- **THEN** each operation returns the documented status, creation reports its resource Location, the body changes under the same ID, and subsequent reads return `404 skill_not_found`

#### Scenario: List with pagination
- **WHEN** a client lists skills
- **THEN** it receives `{items, next_cursor}` in ascending opaque ID order with the shared limit bounds and cursor semantics
- **AND** edits between pages do not change ordering by ID

### Requirement: Skill requests validate instruction fields

Create SHALL require nonblank name and description and a string body, which can be empty. Optional project_label SHALL default to null. PATCH SHALL preserve omitted fields, allow null only to clear project_label, and reject unknown or immutable fields. Invalid JSON, types, blank names after trimming, blank descriptions, and invalid parameters SHALL return `400 validation_error` with field locations and no partial writes.

#### Scenario: Strict body and null handling
- **WHEN** a write supplies an unknown field, client-assigned ID, null body, or whitespace-only name or description
- **THEN** it returns `400 validation_error` without changing storage

#### Scenario: Clear reserved metadata
- **WHEN** a patch sets project_label to null and omits body
- **THEN** the label is cleared and the stored body is preserved

### Requirement: Skill failures use existing problem documents

Skill errors SHALL use application/problem+json. Well-formed unknown resource IDs SHALL return `404 skill_not_found`. Duplicate names SHALL return `409 skill_name_conflict` under the managed name comparison rule. Deleting an attached skill SHALL return `409 skill_in_use`, including attachments to archived agents. These failures SHALL leave storage intact.

#### Scenario: Attached deletion
- **WHEN** a client deletes a skill referenced by an active or archived agent
- **THEN** it receives `409 skill_in_use` and the skill and references remain readable

#### Scenario: Duplicate or unknown resource
- **WHEN** a client creates or renames to a conflicting Skill name, or reads, patches, or deletes an unknown Skill ID
- **THEN** the API returns the matching documented problem status and code

### Requirement: Agent resources expose and replace skill attachments

On implementations advertising skills, Agent responses SHALL include ordered unique `skill_ids`. Agent create SHALL accept skill_ids defaulting to an empty array. Agent PATCH SHALL preserve omitted attachments and replace them when supplied, with an empty array detaching all. Null and duplicate IDs SHALL return `400 validation_error`. An unknown attached ID SHALL return `404 skill_not_found`. Validation and writing SHALL be atomic.

#### Scenario: Attach and detach
- **WHEN** a client creates an agent with multiple skill IDs and later patches skill_ids to an empty array
- **THEN** responses report the attachments in supplied order followed by no attachments

#### Scenario: Invalid attachment leaves all fields intact
- **WHEN** an agent patch changes its name and supplies an unknown skill ID
- **THEN** it returns `404 skill_not_found` and preserves the name and attachments

#### Scenario: Archived agent remains protected
- **WHEN** a client changes attachments on an archived agent
- **THEN** the existing `409 agent_archived` behavior applies

### Requirement: Session responses expose captured skill values

On implementations advertising skills, every nonnull session agent snapshot SHALL expose `skills` containing full captured Skill values in attachment order. Legacy snapshots with no skills SHALL expose an empty array. Existing null snapshots SHALL remain null. Reads SHALL use captured values independently of the current skill or agent records.

#### Scenario: Shared skill changes after capture
- **WHEN** a client creates a session by agent reference, edits a shared skill, and creates a second session
- **THEN** the two snapshots contain their respective captured values, and the earlier snapshot remains unchanged on later reads

#### Scenario: Skill is detached and deleted
- **WHEN** a captured skill is detached from every agent and deleted
- **THEN** existing sessions retain its full captured data and new sessions omit it
