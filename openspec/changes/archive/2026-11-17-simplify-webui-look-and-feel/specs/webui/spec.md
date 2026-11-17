# WebUI Delta

## MODIFIED Requirements

### Requirement: Connect to a compatible API
The UI SHALL attempt the same-origin API on startup and offer an API base URL and bearer token when connection needs intervention. It SHALL show the implementation, version and capabilities returned by `getInfo` on System only, and distinguish unreachable servers, unauthorized responses and unsupported API versions. After authentication it SHALL resolve the requested route, including the startup landing route.

#### Scenario: Connect to a compatible server
- **WHEN** a user connects to a reachable supported API
- **THEN** the UI opens the requested route or resolves the startup landing route
- **AND** server identity and capabilities are available on System only

#### Scenario: Public info does not authenticate
- **WHEN** `getInfo` succeeds but a protected operation returns 401
- **THEN** the UI returns to sign-in and requests valid credentials

#### Scenario: Server unreachable
- **WHEN** startup cannot reach the API
- **THEN** the UI offers retry and explains how to start the server

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links showing title or a muted dash, last activity, message count and running state, with participant names when available. The UI SHALL support creating a session with backend, system prompt and maximum steps, renaming in the header, and confirmed deletion from either menu.

#### Scenario: Open a session by link
- **WHEN** a user opens a hash URL for a session
- **THEN** the UI opens that session without server-side route rewriting

#### Scenario: Read compact session rows
- **WHEN** a row has an empty title and one message
- **THEN** it displays a muted dash with an accessible fallback name, “1 message”, and its last activity
- **AND** session IDs and backend IDs are absent from row text

#### Scenario: Delete a session from the list
- **WHEN** a user hovers over a row, focuses within it by keyboard, or uses touch
- **THEN** the row overflow trigger is available and exposes Delete with confirmation
- **AND** the row exposes no inline Rename or Delete action

#### Scenario: Delete an active session
- **WHEN** deletion returns `409 session_busy`
- **THEN** the UI explains that the session has a running turn

### Requirement: Send and cancel turns
Enter SHALL submit nonempty composer text, Shift+Enter SHALL insert a newline, and sending SHALL be disabled during an active turn. A per-turn backend override SHALL be optional. Stop SHALL request cancellation and reflect the actual returned or streamed outcome.

#### Scenario: Submit a turn
- **WHEN** a turn is accepted
- **THEN** the user message appears immediately, is reconciled by its returned id, and streaming begins

#### Scenario: Busy session on send
- **WHEN** sending returns `409 session_busy`
- **THEN** the UI obtains the active turn from the session and attaches to it without presenting the unsent text as stored

#### Scenario: Use the compact composer
- **WHEN** the conversation composer is empty
- **THEN** the textarea occupies one line plus padding and has an accessible name
- **AND** it grows to about eight lines as the user types, then scrolls internally
- **AND** an accessible Send icon sits inside the control and is replaced by Stop during an active turn

#### Scenario: Choose the backend for one message
- **WHEN** a user selects another configured backend from the composer chip and the send is accepted
- **THEN** the request overrides the backend for that turn and the composer selection returns to the session default
- **AND** the header continues to show the session backend when available

## ADDED Requirements

### Requirement: Conversation identity and details
The conversation header SHALL show the editable title or a muted dash, available participant names as chips, the available session backend, message count and last activity. Its menu SHALL offer Rename, Copy session ID, Details and Delete. Details SHALL show the session ID with a copy action, creation and last-activity timestamps, and available participant and configuration data.

#### Scenario: Rename and inspect a conversation
- **WHEN** the user activates the title or chooses Rename from the header menu
- **THEN** the title becomes editable in place and a successful save updates both header and list

#### Scenario: Open conversation details
- **WHEN** the user opens Details from the header menu
- **THEN** a popover shows the session ID, full timestamps and any available backend, system prompt, maximum steps and participant information

#### Scenario: Participant data unavailable
- **WHEN** the API supplies configuration without participant identity
- **THEN** the UI omits participant names and uses a generic composer placeholder

#### Scenario: Delete from the header
- **WHEN** the user selects Delete in the header and confirms
- **THEN** successful deletion removes the session from the list and navigates away from its route

### Requirement: Session activity labels
Activity labels SHALL use the same local calendar grouping as the sidebar and expose the full timestamp in a tooltip. The creation timestamp SHALL appear in conversation Details.

#### Scenario: Format last activity across date boundaries
- **WHEN** last activity is today, yesterday, in Previous 7 days, or older
- **THEN** the compact label is respectively the time, Yesterday, the abbreviated weekday, or the date

### Requirement: Full-width transcript
The transcript SHALL span its content area with consistent horizontal padding. Running prose SHALL have a configurable reading measure. Code blocks, tables and tool blocks SHALL use the available content width.

#### Scenario: View a conversation in a wide window
- **WHEN** the content area exceeds the prose measure
- **THEN** message rows, code blocks, tables and tool blocks use the available width while running prose stops at its measure

### Requirement: Continuous assistant text
Consecutive text deltas for a single assistant response SHALL form one text part. Rendering SHALL preserve authored Markdown boundaries and SHALL keep a contiguous run of assistant text fragments together for both streaming and stored messages.

#### Scenario: Render a single paragraph from fragments
- **WHEN** several text deltas form a single paragraph with no authored Markdown break
- **THEN** the streamed draft and the stored reply each display one paragraph with the original text
- **AND** the assembled assistant message contains one text part for that run

#### Scenario: Preserve authored structure
- **WHEN** an assistant reply includes an explicit Markdown paragraph break or separates text with reasoning
- **THEN** authored paragraph breaks and intervening reasoning remain intact
