## MODIFIED Requirements

### Requirement: Session operations
The API SHALL expose `createSession` (201 with `Location`; body selects an agent by ID when supported or carries inline configuration), `listSessions` (newest-updated first, filter `agent_id`), `getSession` (summary incl. `active_turn_id` or null), `updateSession` (JSON merge patch; `title` mutable, plus `panel` on implementations advertising `session-panel` and `project_id` on implementations advertising `session-project-move`) and `deleteSession` (204; `409 session_busy` while a turn runs).

#### Scenario: createSession returns 201 with inline agent config
- **WHEN** `createSession` is invoked with an inline agent configuration
- **THEN** the response is `201` and carries the session

#### Scenario: createSession returns 201 with an agent reference
- **WHEN** `createSession` is invoked with an active Agent ID on an implementation supporting Agent operations
- **THEN** the response is `201` and carries the session and its `Location`

#### Scenario: listSessions is newest-updated first
- **WHEN** `listSessions` is invoked
- **THEN** sessions are ordered newest-updated first

#### Scenario: deleteSession rejects busy session
- **WHEN** `deleteSession` is invoked while a turn runs
- **THEN** the response is `409 session_busy`

### Requirement: Sessions can be created and filtered by project

With `projects`, `createSession` SHALL accept optional nullable `project_id` in either creation mode and persist a valid reference. Create, read, list and update responses SHALL include the stored nullable `project_id`. `listSessions` SHALL accept `project_id`, intersect it with `agent_id` when supplied, and preserve newest-updated ordering and cursor pagination. Session patch SHALL preserve membership unless `session-project-move` is advertised and `project_id` is supplied.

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

- **WHEN** a client sends a malformed project ID, supplies project_id on session patch without `session-project-move`, or sends a project creation or list selector to an implementation without `projects`
- **THEN** the implementation returns `400 validation_error` for `project_id`

## ADDED Requirements

### Requirement: Patch session membership

Servers supporting moves SHALL advertise `session-project-move` alongside `projects`. Authenticated `PATCH /v1/sessions/{session_id}` with `application/merge-patch+json` SHALL accept an opaque project ID or null in `project_id`. Omission SHALL preserve membership. The server SHALL apply all supplied fields atomically under existing session and workspace access checks and return the updated session with 200.

#### Scenario: Assign, switch and detach

- **WHEN** the client sets project_id to A, then B, then null
- **THEN** each response and subsequent read show the same session ID and the requested membership
- **AND** filtered lists reflect each change and repeating a destination leaves membership unchanged

#### Scenario: Validate the whole patch

- **WHEN** a client combines a title change with a malformed project_id or an unknown field
- **THEN** the response is 400 validation_error and no fields change

#### Scenario: Inaccessible project

- **WHEN** a well-formed destination does not exist or is outside the active workspace
- **THEN** the response is 404 project_not_found and no fields change

#### Scenario: Busy session

- **WHEN** a client requests a different membership during an active turn or scenario
- **THEN** the response is 409 session_busy and no fields change
