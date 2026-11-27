# Spec Delta

## ADDED Requirements

### Requirement: Render an agent's structured questions in chat
On a server advertising `user-input`, the WebUI SHALL show one inline card per actionable request, identify it as from the agent, and present all questions and options in the supplied order. Each question SHALL offer labelled single-choice or multiple-choice controls as appropriate and a visible free-text field. Question text, option labels and descriptions SHALL render as literal text.

#### Scenario: An agent asks several questions together
- **WHEN** a request contains single-choice and multiple-choice questions
- **THEN** one card presents all the questions with their respective controls, descriptions when supplied, and a free-text answer field for each
- **AND** the fields and actions can be used with the keyboard

#### Scenario: Agent text resembles markup
- **WHEN** any display field contains markup or a URL
- **THEN** the card displays it literally without executing markup, creating links or loading assets

### Requirement: Answer or dismiss the entire request
The WebUI SHALL submit one answer per question, using valid option selections or nonblank free text for each. Dismiss SHALL be available without completing any answer. Either action SHALL resolve the pending request on the original turn. The card SHALL prevent duplicate actions while a submission is in flight and preserve editable answers after a retryable failure if the request remains pending.

#### Scenario: Submit mixed answers
- **WHEN** the user selects options for one question and uses free text for another
- **THEN** Submit sends their answers together and the original turn continues without another chat message
- **AND** each answer includes exactly one answer type and meets its selection cardinality

#### Scenario: Decline a request
- **WHEN** the user chooses Dismiss with an incomplete form
- **THEN** the WebUI dismisses the entire request and the original turn continues with a declined outcome

#### Scenario: A submission loses a race
- **WHEN** a request has already been resolved or cancelled elsewhere
- **THEN** the WebUI refreshes the current session and shows the confirmed state without recording or presenting the attempted answer as accepted

#### Scenario: Submission fails while the request is still pending
- **WHEN** a submission fails and the request remains actionable
- **THEN** the WebUI reports the problem, keeps the draft answers and allows retry

### Requirement: Keep question outcomes in the transcript
A resolved card SHALL remain at the question's place in the transcript as read-only history. It SHALL show each question with the accepted option labels or free-text answer, or indicate that the whole request was dismissed. A recorded question closed by turn cancellation SHALL remain visible without answer controls. Displayed answers SHALL be literal text.

#### Scenario: Reopen a session after the turn has continued
- **WHEN** stored messages contain an original question call and a linked answer or dismissal
- **THEN** the transcript reconstructs one read-only card from those messages independently of stream replay

#### Scenario: The accepted answer arrives through another client
- **WHEN** a request resolves while the chat is open
- **THEN** its controls close and the card displays the persisted answer or dismissal when the linked result becomes available

### Requirement: Recover a session's waiting state
The WebUI SHALL show a distinct waiting-for-user indication in chat and session navigation and restore a pending card when the user opens or reloads the session. Repeated discovery or replay SHALL keep one actionable card per request. The waiting indication SHALL clear when the server confirms resolution or cancellation. Servers without `user-input` SHALL retain normal chat behavior without structured-input requests.

#### Scenario: Restore a request without replay
- **WHEN** a user opens or reloads a waiting session whose earlier events are unavailable
- **THEN** the pending request is available to answer or dismiss on the existing turn
- **AND** the normal composer remains disabled while the turn is active and Stop remains available

#### Scenario: Discovery and event replay overlap
- **WHEN** a pending request is discovered and then replayed in the event stream
- **THEN** one card is available and any current draft answers are preserved
- **AND** replay of a resolved request cannot reopen it

## MODIFIED Requirements

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links showing title or a muted dash, last activity, the configured agent's participant name when available, a nonzero message count in square brackets without the word “messages”, and active-turn state, in that order after the title. The agent name SHALL come from the participant whose kind is `agent` and whose ID matches the session's `agent_id`; when no matching participant label is available, the name SHALL be omitted. A zero message count SHALL remain hidden. Accessible row names SHALL continue to describe the message count. New chat SHALL let users select an active agent and submit its `agent_id`, with `project_id` only when an eligible project is selected. The UI SHALL support renaming in the header and confirmed deletion from either menu.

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

### Requirement: Display the complete persisted transcript
The UI SHALL fetch all message pages in ascending order and render typed content parts by role, including user and assistant text, collapsed reasoning, and collapsible tool calls and results with formatted JSON. Recognized structured user-input calls and linked outcomes SHALL be rendered as question cards. Unknown response fields SHALL be ignored. Unknown content part types SHALL render as collapsed auxiliary blocks that identify the unsupported type without displaying its payload.

#### Scenario: Messages span pages
- **WHEN** a session has more messages than one page
- **THEN** the UI displays all pages in their stored order

#### Scenario: Unknown content part
- **WHEN** a persisted message contains a content part type the WebUI does not recognize
- **THEN** the WebUI displays a collapsed auxiliary block identifying that type
- **AND** it does not display the unknown part's payload

### Requirement: Recover the event stream
The UI SHALL read authenticated SSE with fetch, parse split frames, LF and CRLF, heartbeat comments, multiline data, event and id fields, and retry dropped streams with exponential backoff and jitter from the last processed event id.

#### Scenario: Resume after a disconnect
- **WHEN** the stream drops after an event has been processed
- **THEN** the UI reconnects with `Last-Event-ID` and applies replay without duplicate output

#### Scenario: Events have expired
- **WHEN** the stream returns `410 events_expired`
- **THEN** the UI recovers an active structured-input turn by refreshing persisted state and opening a fresh stream when supported
- **AND** if fresh streaming is unavailable, it refreshes pending input and transcript state while polling the turn until terminal
- **AND** it retains terminal polling and transcript refresh for servers without structured input support

#### Scenario: Reload during a turn
- **WHEN** a user opens or reloads a session with an active turn
- **THEN** the UI reattaches and rebuilds the draft from replayed events
