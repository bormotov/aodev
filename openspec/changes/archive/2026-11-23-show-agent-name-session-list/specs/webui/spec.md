# Spec Delta

## MODIFIED Requirements

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links showing title or a muted dash, last activity, the configured agent's participant name when available, a nonzero message count in square brackets without the word “messages”, and running state, in that order after the title. The agent name SHALL come from the participant whose kind is `agent` and whose ID matches the session's `agent_id`; when no matching participant label is available, the name SHALL be omitted. A zero message count SHALL remain hidden. Accessible row names SHALL continue to describe the message count. New chat SHALL let users select an active agent and submit only its `agent_id` to create a session. The UI SHALL support renaming in the header and confirmed deletion from either menu.

#### Scenario: Open a session by link
- **WHEN** a user opens a hash URL for a session
- **THEN** the UI opens that session without server-side route rewriting

#### Scenario: Read compact session rows
- **WHEN** a row has an empty title, one message, a last activity time, and an agent participant label
- **THEN** it displays a muted dash with an accessible fallback name
- **AND** its metadata shows the last activity, agent name, and `[1]` in that order
- **AND** the accessible row name describes the one-message count
- **AND** session IDs and backend IDs are absent from row text

#### Scenario: Show a plural message count compactly
- **WHEN** a session row has four messages
- **THEN** its message count appears as `[4]` without the word “messages”

#### Scenario: Agent label is unavailable
- **WHEN** a session has no participant whose kind and ID match its configured agent, or that participant has no label
- **THEN** the row omits the agent name and keeps the last activity before the message count

#### Scenario: Start a conversation with an agent
- **WHEN** a user selects an active agent from the available agent pages and submits New chat
- **THEN** the WebUI posts its ID as `agent_id` without inline backend, model, prompt, or maximum steps
- **AND** it opens the returned session and remembers the agent after success

#### Scenario: No active agents
- **WHEN** agent loading completes and there are no active agents
- **THEN** New chat disables submission and links to Agents to create one

#### Scenario: The selected agent becomes unavailable
- **WHEN** creation returns `agent_archived` or `agent_not_found`
- **THEN** New chat shows the failure, refreshes the list, and clears the rejected selection so the user can choose another agent

#### Scenario: Delete a session from the list
- **WHEN** a user hovers over a row, focuses within it by keyboard, or uses touch
- **THEN** the row overflow trigger is available and exposes Delete with confirmation
- **AND** the row exposes no inline Rename or Delete action

#### Scenario: Delete an active session
- **WHEN** deletion returns `409 session_busy`
- **THEN** the UI explains that the session has a running turn
