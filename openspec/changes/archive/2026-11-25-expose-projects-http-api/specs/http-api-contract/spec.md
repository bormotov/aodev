# HTTP API Contract Spec Delta

## ADDED Requirements

### Requirement: Project operations are discoverable and workspace-scoped

Implementations supporting project management SHALL advertise `projects` and return `active_workspace_id` in `getInfo`. They SHALL expose authenticated POST and GET on `/v1/workspaces/{workspace_id}/projects` and GET, PATCH and DELETE on `/v1/workspaces/{workspace_id}/projects/{project_id}`. Project responses SHALL contain opaque `id` and `workspace_id`, `name`, and nullable workspace-relative `directory`.

#### Scenario: Complete project lifecycle

- **WHEN** a client creates, reads, patches, and deletes a project
- **THEN** create returns 201 with the Project and its Location, read and patch return 200 with the Project, and delete returns 204
- **AND** patch preserves the identity and workspace

#### Scenario: List projects in a workspace

- **WHEN** a client lists projects in a visible workspace
- **THEN** it receives only that workspace's projects in ascending opaque ID order with shared cursor pagination, including an empty page when no projects exist

#### Scenario: Unknown or inaccessible resource

- **WHEN** the workspace in a project route is unknown or unavailable to the caller
- **THEN** the API returns `404 workspace_not_found`
- **AND** a project ID that is unknown or belongs to another workspace on a visible workspace route returns `404 project_not_found`

#### Scenario: Protected operations and capability discovery

- **WHEN** a request lacks valid credentials on a bearer-protected implementation
- **THEN** project operations return `401 unauthorized` with the bearer challenge
- **AND** implementations without `projects` omit the project routes

### Requirement: Project writes validate names and directories

Project create SHALL require a nonblank name and accept an optional nullable directory. Merge patch SHALL change only supplied name and directory fields. Names SHALL be trimmed with case-sensitive comparison within the workspace. A nonnull directory SHALL be a relative path resolving to an existing accessible directory within that workspace. Invalid inputs SHALL return `400 validation_error` with the offending field.

#### Scenario: Edit the name or clear the directory

- **WHEN** a client patches only the name or explicitly sets the directory to null
- **THEN** the other field retains its value
- **AND** an omitted or null directory creates a valid directoryless project

#### Scenario: Invalid request leaves storage intact

- **WHEN** a write supplies an unknown or immutable field, a null or blank name, or an absolute, missing, inaccessible, escaping or nondirectory path
- **THEN** the API returns a Problem response and the write has no effect

#### Scenario: Conflicting name is scoped to its workspace

- **WHEN** a create or rename requests a name already used in that workspace after trimming
- **THEN** the API returns `409 project_name_conflict` and commits no changes
- **AND** the same name in another workspace is valid
- **AND** a pre-existing duplicate remains editable when its comparison name is unchanged

### Requirement: Project deletion preserves session membership

The API SHALL reject deletion with `409 project_in_use` while any session references the project. Deletion and session creation SHALL prevent dangling references under concurrent requests. Project deletion SHALL leave workspace files and agent attachments intact.

#### Scenario: Deletion races with session creation

- **WHEN** project deletion and session creation for the same project race
- **THEN** either session creation succeeds and deletion conflicts, or deletion succeeds and creation fails with `404 project_not_found`

#### Scenario: Delete after the last session is removed

- **WHEN** a client deletes a project after deleting its last session
- **THEN** project deletion succeeds and later reads return `404 project_not_found`

### Requirement: Sessions can be created and filtered by project

With `projects`, `createSession` SHALL accept optional nullable `project_id` in either creation mode and persist a valid reference. Create, read, list and update responses SHALL include the stored nullable `project_id`. `listSessions` SHALL accept `project_id`, intersect it with `agent_id` when supplied, and preserve newest-updated ordering and cursor pagination. Session patch SHALL keep membership immutable.

#### Scenario: Use the stored membership

- **WHEN** an eligible agent or valid inline request creates a session for a visible project in the active workspace
- **THEN** the session reports that project ID and later reads and turns use the same membership after a project rename or directory update
- **AND** the filtered list contains only matching sessions across all pages

#### Scenario: Preserve projectless sessions

- **WHEN** creation omits `project_id` or submits null, or a supporting server reads a pre-existing projectless session
- **THEN** the session's project ID is null
- **AND** the unfiltered session list continues to include projectless sessions

#### Scenario: Unknown or incompatible project

- **WHEN** a valid create or list request selects a project that is unknown or outside the active workspace
- **THEN** the API returns `404 project_not_found`
- **AND** a rejected create persists neither a session nor an inline agent
- **AND** a project selection preserves existing agent eligibility rules and errors

#### Scenario: Project selection is optional for existing clients

- **WHEN** a client sends a malformed project ID, attempts to set membership on session patch, or sends a project creation or list selector to an implementation without `projects`
- **THEN** the implementation returns `400 validation_error` for `project_id`

### Requirement: The API exposes a contextual Skill catalog

Implementations offering contextual Skill discovery SHALL advertise `project-skill-catalog` alongside `projects`, `agents`, `skills` and `skill-references`. Authenticated `GET /v1/skill-catalog` (`listSkillCatalog`) SHALL expose a paginated list of metadata with IDs, names, descriptions, origin, scope labels and qualified references. Existing managed and disk Skill operations SHALL retain their current representations and behavior.

#### Scenario: List every visible scope

- **WHEN** a client lists the catalog without selectors
- **THEN** it sees global managed definitions, the active workspace definitions, and eligible definitions of stored projects in that workspace
- **AND** entries report `origin` as `global`, `workspace` or `project`
- **AND** workspace and project entries carry their opaque scope ID and display label, with the current project name as the project label
- **AND** global entries have no scope ID and use the label `Global`

#### Scenario: Page through metadata

- **WHEN** a client lists a catalog with multiple definitions sharing a name
- **THEN** the definitions remain distinct and pages over an unchanged result have no skipped or duplicate entries
- **AND** the catalog uses the shared `{items, next_cursor}` envelope and limit bounds
- **AND** the catalog exposes metadata and canonical `skill_ref` values while omitting bodies, raw frontmatter and absolute paths

### Requirement: Context selectors restrict the Skill catalog

The catalog SHALL accept optional `project_id` and `agent_id` query selectors. A project selector SHALL restrict project entries to that project. An agent selector SHALL restrict results to scopes eligible for that agent to attach. Both selectors SHALL intersect before pagination. The catalog SHALL return `404 project_not_found` or `404 agent_not_found` for an unknown or out-of-scope selector.

#### Scenario: Select an agent and project

- **WHEN** a client selects a visible global or active-workspace agent and a visible project in the active workspace
- **THEN** the result contains eligible global, workspace, and selected project definitions whether or not they are attached
- **AND** a canonical reference offered for an active agent can be submitted as a new attachment while its definition remains available

#### Scenario: Select an agent without a project

- **WHEN** a client selects a visible agent and omits the project selector
- **THEN** the result includes eligible definitions across all stored projects in the active workspace

#### Scenario: A selector is malformed

- **WHEN** a request supplies an empty or malformed `project_id` or `agent_id`
- **THEN** the API returns `400 validation_error` with the offending field

#### Scenario: Show project changes without a restart

- **WHEN** a client creates, renames, moves, clears the directory of, or deletes a project
- **THEN** subsequent catalog reads reflect the current project names and eligible directories
- **AND** a directoryless or unavailable project still allows eligible workspace and global definitions
