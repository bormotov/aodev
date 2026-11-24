# Spec Delta

## MODIFIED Requirements

### Requirement: Agent operations expose persistent resources

The v1 API SHALL advertise `agents` in `getInfo` when it supports Agent operations and session creation by reference. Agent operations SHALL use the existing bearer security. An Agent SHALL expose its server-assigned opaque `id`, `name`, `backend_id`, nullable `model`, `system_prompt`, `max_steps`, and `archived` state.

#### Scenario: Create and read an agent
- **WHEN** a client sends a valid `POST /v1/agents` (`createAgent`)
- **THEN** it receives `201`, the Agent with `archived: false`, and a `Location` header
- **AND** `GET /v1/agents/{agent_id}` (`getAgent`) returns that Agent

#### Scenario: List agents
- **WHEN** a client calls `GET /v1/agents` (`listAgents`)
- **THEN** it receives `200` and `{items, next_cursor}` with eligible agents in ascending ID order, including eligible archived records
- **AND** `limit` and `cursor` follow the shared pagination contract

#### Scenario: Access requires credentials when authentication is enabled
- **WHEN** a client invokes a protected Agent operation without valid credentials
- **THEN** the API returns `401 unauthorized` with a bearer challenge

## ADDED Requirements

### Requirement: Agent scope is exposed through the v1 API

Implementations supporting agent scope SHALL advertise `agent-scope` in `getInfo` and include nullable `active_workspace_id`, an opaque ID for the active workspace. Agent responses SHALL include nullable `workspace_id`, with null representing global scope. The server SHALL resolve the active workspace for listing and new session selection.

#### Scenario: A client connects to a server with agent scope
- **WHEN** a client reads `getInfo` from a server advertising `agent-scope`
- **THEN** it receives the active workspace ID or null when there is no workspace

#### Scenario: A client reads agent scope
- **WHEN** an Agent is returned by a create, list, get, update, or archive operation on a server advertising `agent-scope`
- **THEN** the response includes its stored workspace ID or null for global scope

### Requirement: Agent writes accept workspace scope

Agent create and patch SHALL accept optional nullable `workspace_id`. Omission on create SHALL default to global. Omission on patch SHALL preserve the binding. Explicit null SHALL set global scope. A supplied non-null ID SHALL match the active workspace. Invalid values SHALL return `400 validation_error` for `workspace_id` and leave storage intact.

#### Scenario: Bind and clear scope
- **WHEN** a client creates an Agent with the active workspace ID, patches another field, and then patches `workspace_id` to null
- **THEN** the workspace binding survives the unrelated edit and the final response reports global scope under the same Agent ID

#### Scenario: Establish a workspace binding on edit
- **WHEN** a client patches a global Agent with the active workspace ID
- **THEN** the response reports the new binding under the same Agent ID

#### Scenario: Reject an invalid or unavailable workspace
- **WHEN** a client supplies an invalid ID, an ID different from the active workspace, or a non-null ID without an active workspace
- **THEN** the write fails with `400 validation_error` for `workspace_id`, with no changes applied

### Requirement: New sessions require an eligible agent

On implementations advertising `agent-scope`, `createSession` by agent reference SHALL return `404 agent_not_found` for an agent bound to another workspace or for any workspace-bound agent when there is no active workspace. An ineligible request SHALL leave storage intact. Existing session operations SHALL continue to resolve the stored agent reference.

#### Scenario: A client submits an ineligible agent ID directly
- **WHEN** a client posts a known workspace-bound agent ID outside that workspace
- **THEN** the API returns `404 agent_not_found` and creates no session

#### Scenario: Existing session and new selection are evaluated separately
- **WHEN** a global agent with an existing chat becomes workspace-bound and a client outside that workspace accesses the chat
- **THEN** the chat is still readable and resumable with the original agent ID
- **AND** a new session by that agent ID is rejected in that context
