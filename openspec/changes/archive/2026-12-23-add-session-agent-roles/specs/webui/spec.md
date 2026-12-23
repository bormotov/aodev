# Spec Delta

## ADDED Requirements

### Requirement: Choose additional roles in New chat
With `session-roles`, New chat SHALL show **Agent role in this chat** with the selected agent's current role read-only or an explicit empty state. Users SHALL be able to select multiple other active roles from the complete paginated registry. Changing agents SHALL refresh both lists and retain only still-eligible selections. New chats SHALL start without selected extras.

#### Scenario: Switch agents
- **WHEN** the user selects B and C for an agent with A and switches to an agent with B
- **THEN** B is read-only, A is selectable and only C remains selected
- **AND** submission sends only C in `session_role_ids` alongside the usual agent and optional project

#### Scenario: Start with a remembered agent
- **WHEN** New chat preselects the last agent and a selectable role appears on a later page
- **THEN** the agent's current role is read-only, the later role is reachable and no earlier chat selection carries over

#### Scenario: Stale selection
- **WHEN** creation fails with `role_not_found` or `role_archived`
- **THEN** the form explains the failure, refreshes roles, removes invalid selections and waits for the user to resubmit

#### Scenario: Older server
- **WHEN** the server lacks `session-roles`
- **THEN** New chat omits the section, role queries and new request field
