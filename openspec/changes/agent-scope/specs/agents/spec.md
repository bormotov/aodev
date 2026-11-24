# Spec Delta

## MODIFIED Requirements

### Requirement: Agent records can be listed with cursor pagination

The store SHALL list agents in ascending opaque ID order with a bounded page size and opaque continuation cursor. It SHALL include archived records eligible in the active workspace and preserve continuation if a previously returned agent is updated or archived. Workspace eligibility SHALL be applied before pagination.

#### Scenario: An archived agent appears in the list
- **WHEN** an eligible agent is archived and the agent listing is retrieved
- **THEN** the agent is returned with its archived state

#### Scenario: An update between pages preserves ordering
- **WHEN** an agent on the first page is renamed or archived before the next page is read
- **THEN** the next page starts after the last ID of the first page

#### Scenario: Ineligible records fall between eligible records
- **WHEN** a client pages through agents and records from another workspace fall between eligible records
- **THEN** each page contains only eligible records and continuation reaches every eligible record in order

## ADDED Requirements

### Requirement: Agent scope controls listing and new session selection

An agent SHALL be global or bound to exactly one workspace. Existing global agents SHALL remain global. A global agent SHALL be eligible in any workspace or without a workspace. A workspace-bound agent SHALL be eligible only when the active workspace matches its binding. Eligibility SHALL be checked when creating a new session by agent reference.

#### Scenario: An agent is used in different contexts
- **WHEN** the same agent records are evaluated in the bound workspace, a different workspace, and without a workspace
- **THEN** global agents are eligible in all three contexts and the workspace-bound agent is eligible only in its bound workspace

#### Scenario: Scope changes while selecting an agent
- **WHEN** an agent's scope changes concurrently with new session creation by reference
- **THEN** the session is created only if the agent is eligible at the point of creation

#### Scenario: Scope changes after a chat is created
- **WHEN** the scope of a referenced agent changes
- **THEN** existing chats keep their agent references and history and remain readable and resumable
