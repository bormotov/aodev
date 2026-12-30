# Spec Delta

## ADDED Requirements

### Requirement: Effective Skill choices for a board launch

Servers advertising task-run-skill SHALL support task-result-history, project-board-runs and skill-references. Authenticated GET /v1/workspaces/{workspace_id}/projects/{project_id}/board/run-skills (listProjectBoardRunSkills) SHALL accept agent_id and optional ordered session_role_ids under session-roles. It SHALL list only effective attached Skills for that prospective membership with qualified skill_ref, name, description and origin, under normal project and board access rules.

#### Scenario: Resolve the prospective membership

- **WHEN** the agent has a direct attachment, an inherited attachment, a selected session-role grant and an explicitly excluded grant
- **THEN** the response includes the first three where resolvable, respects the exclusion and omits merely attachable catalog entries and automatic guidance without an attachment
- **AND** the response contains no instruction bodies and the read creates no session, turn, worker or board event

#### Scenario: Empty or invalid choices

- **WHEN** a valid agent has no eligible Skills
- **THEN** the response is an empty list of choices
- **WHEN** the caller supplies an inaccessible agent, disabled board or invalid role selection
- **THEN** the read follows the same access and membership validation rules as Run without exposing unrelated Skills

### Requirement: Validate a requested Skill on launch

A fresh v2 Run with skill_ref SHALL resolve the exact qualified reference against current effective attachments for the confirmed single participant. Invalid shapes, groups and scenarios with skill_ref SHALL return 400 validation_error. A well-formed but unavailable reference SHALL return 409 board_run_skill_unavailable. Rejection SHALL leave no session, message, worker, history, association or board event.

#### Scenario: Selection changed after preview

- **WHEN** a matching name still exists elsewhere but the chosen attachment is no longer available
- **THEN** the server rejects the fresh request and neither substitutes that name nor starts a plain run

#### Scenario: Other admission checks

- **WHEN** a valid Skill is selected but a dependency blocks a fresh run or the description is blank
- **THEN** existing admission checks still prevent the launch

### Requirement: Requested Skill receipt and history

The v2 Run receipt, v1 run history items and corresponding card task results SHALL include skill_ref and skill_name together when selected, using immutable launch-time values. The replay comparison SHALL include the requested reference or its absence. Authorized identical retries SHALL reuse the original receipt before mutable Skill checks. Unknown request fields SHALL remain rejected.

#### Scenario: Lost response after selection changed

- **WHEN** an authorized caller retries identical launch input after the Skill is detached
- **THEN** the original receipt including both Skill fields is returned without a second message or worker
- **AND** adding, changing or removing skill_ref under the same launch_id returns 409 project_board_run_conflict

#### Scenario: Launch without a selection

- **WHEN** no selection was supplied or a historical launch predates the capability
- **THEN** the requested Skill fields are absent and existing readers retain their previous behavior

## MODIFIED Requirements

### Requirement: Start and finish contracts

Take SHALL require request_id. Finish SHALL require request_id, worker_id and nonblank summary and record completed. Both SHALL return 200 with the updated card and the admitted worker or saved result respectively. Runs and Take into chat SHALL retain strict inputs, replay keys, admission status and responses with worker_id. With task-run-skill only v2 Run SHALL additionally accept optional skill_ref. Existing access checks SHALL apply.

#### Scenario: Retry or conflict

- **WHEN** an authorized caller retries the same operation key and inputs
- **THEN** the original receipt is returned without duplicate effects
- **AND** changed input under a Take or Finish key returns 409 board_work_request_conflict

#### Scenario: Reject invalid finish

- **WHEN** a user omits the summary, uses whitespace only or sends unsupported fields
- **THEN** the server returns 400 validation_error without removing a worker
- **AND** an unavailable worker on the authorized card, a stale target or a scenario-controlled worker returns 409 board_worker_conflict for an otherwise valid finish
