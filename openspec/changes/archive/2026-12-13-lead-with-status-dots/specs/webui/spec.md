# Spec Delta

## ADDED Requirements

### Requirement: WebUI status dots lead their content

The WebUI SHALL place each existing status dot first in its local link, row, notice, tab, or control group. Each dot SHALL retain its state colors and accessible text.

#### Scenario: Read linked and inline status indicators

- **WHEN** the WebUI displays the System connection link, a status-bearing list row, a readiness result, or a session sidebar error notice
- **THEN** the dot appears before the visible label or message in that group at both wide and narrow viewport widths

## MODIFIED Requirements

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links. The first line SHALL show the title or a muted dash. The metadata line SHALL show last activity, the configured agent's participant name when available, and a nonzero message count in square brackets without the word “messages”, in that order. A running turn SHALL be marked by a status dot before the session title when the session is not waiting for an answer. The accessible row name SHALL describe the running state when the dot appears. The agent name SHALL come from the participant whose kind is `agent` and whose ID matches the session's `agent_id`. The name SHALL be omitted when no matching participant label is available. A zero message count SHALL remain hidden. Accessible row names SHALL continue to describe the message count. New chat SHALL let users select an active agent and submit its `agent_id`, with `project_id` only when an eligible project is selected. The UI SHALL support renaming in the header and confirmed deletion from either menu.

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

#### Scenario: A session waits for an answer
- **WHEN** a session summary reports that the active turn is waiting for user input
- **THEN** the row displays a visible waiting label in the activity position and includes it in the accessible row name
- **AND** the row returns to the running indicator or idle state when refreshed data shows the wait has ended

#### Scenario: A turn is running
- **WHEN** a session has an active turn and is not waiting for an answer
- **THEN** the running status dot appears before the title or its fallback dash, including in nested session rows
- **AND** the accessible row name includes the running state
- **WHEN** that turn finishes or starts waiting for an answer
- **THEN** the running dot disappears

### Requirement: System tabs show configuration change indicators
A configuration tab SHALL show a visible status dot before its label and expose the status to assistive technology when any of its options is pending or shown as overridden. The restart notice SHALL appear above the tab list and count pending options across all sections.

#### Scenario: An inactive tab has a pending removal
- **WHEN** the user views System and Workspace has a pending removal
- **THEN** Workspace shows a dot before its label and the restart notice counts the removal

#### Scenario: An inactive tab has an overridden option
- **WHEN** an option is shown as overridden after a save or reload
- **THEN** its tab shows a dot before its label even while another tab is selected

### Requirement: Respect the chat reader's scroll position

Chat SHALL start with auto-scroll enabled and follow rendered transcript growth in the page content region. When the user scrolls away from the bottom, chat SHALL pause auto-scroll and keep the current reading position as updates arrive. A manual return to the bottom SHALL resume auto-scroll and clear the divider and down arrow. A green or gray status dot SHALL indicate enabled or paused auto-scroll respectively, with an accessible text equivalent.

#### Scenario: Scroll up during a streaming reply

- **GIVEN** the transcript is following a live reply at the bottom
- **WHEN** the user scrolls up and further text or reasoning arrives
- **THEN** the current reading position stays in view as the reply continues growing below
- **AND** the auto-scroll status changes to gray with an accessible paused label

#### Scenario: Return to the bottom manually

- **GIVEN** auto-scroll is paused
- **WHEN** the user manually reaches the bottom
- **THEN** the divider and down arrow disappear and the status changes to green with an accessible enabled label
- **AND** further transcript growth follows the bottom again

#### Scenario: Open another conversation

- **WHEN** the user opens another conversation while auto-scroll is paused
- **THEN** the opened conversation starts with auto-scroll enabled and follows its loading transcript

#### Scenario: Composer controls show the auto-scroll status first

- **WHEN** the chat composer is visible with Session default or an explicitly selected backend
- **THEN** the auto-scroll dot appears first in the controls row below the input, before the backend selector
- **AND** the dot stays in that position whether auto-scroll is enabled or paused
