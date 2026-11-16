# webui Specification

## Purpose

Provide a contract-only browser interface for sessions and conversations, including recovery of detached streaming turns.

## Requirements

### Requirement: Connect to a compatible API
The UI SHALL attempt the same-origin API on startup and offer an API base URL and bearer token when connection needs intervention. It SHALL show the implementation, version and capabilities returned by `getInfo`, and distinguish unreachable servers, unauthorized responses and unsupported API versions. After authentication it SHALL resolve the requested route, including the startup landing route.

#### Scenario: Connect to a compatible server
- **WHEN** a user connects to a reachable supported API
- **THEN** the UI shows its implementation, version and capabilities and opens the session view

#### Scenario: Public info does not authenticate
- **WHEN** `getInfo` succeeds but a protected operation returns 401
- **THEN** the UI returns to sign-in and requests valid credentials

#### Scenario: Server unreachable
- **WHEN** startup cannot reach the API
- **THEN** the UI offers retry and explains how to start the server

### Requirement: Browser credentials have explicit persistence
The token and base URL SHALL persist in local storage. A 401 from any operation SHALL return the user to sign-in. Sign-out SHALL clear saved credentials. The sign-in view SHALL provide a token field and point to `aodev token`.

#### Scenario: Remember choice changes persistence
- **WHEN** a user signs in successfully
- **THEN** the token persists in local storage for subsequent visits

#### Scenario: Sign out
- **WHEN** the user signs out
- **THEN** saved credentials are removed and sign-in is offered

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more, title or Untitled and short id, message count and active-turn indicator. Users SHALL be able to create a session with backend, system prompt and maximum steps, rename it, and delete it after confirmation.

#### Scenario: Delete an active session
- **WHEN** deletion returns `409 session_busy`
- **THEN** the UI explains that the session has a running turn

#### Scenario: Open a session by link
- **WHEN** a user opens a hash URL for a session
- **THEN** the UI opens that session without server-side route rewriting

### Requirement: Display the complete persisted transcript
The UI SHALL fetch all message pages in ascending order and render typed content parts by role, including user and assistant text, collapsed reasoning, and collapsible tool calls and results with formatted JSON. Unknown response fields and content part types SHALL be ignored.

#### Scenario: Messages span pages
- **WHEN** a session has more messages than one page
- **THEN** the UI displays all pages in their stored order

### Requirement: Render model output safely
Assistant Markdown SHALL reject raw HTML and remote images. Links SHALL open in a new tab with `noopener noreferrer`; code blocks SHALL offer copying.

#### Scenario: Hostile output
- **WHEN** model output contains HTML, an unsafe link or a remote image
- **THEN** it cannot execute markup or unsafe link schemes and does not load the image

### Requirement: Send and cancel turns
Enter SHALL submit nonempty composer text, Shift+Enter SHALL insert a newline, and sending SHALL be disabled during an active turn. A per-turn backend override SHALL be optional. Stop SHALL request cancellation and reflect the actual returned or streamed outcome.

#### Scenario: Submit a turn
- **WHEN** a turn is accepted
- **THEN** the user message appears immediately, is reconciled by its returned id, and streaming begins

#### Scenario: Busy session on send
- **WHEN** sending returns `409 session_busy`
- **THEN** the UI obtains the active turn from the session and attaches to it without presenting the unsent text as stored

### Requirement: Show streamed turn progress
The UI SHALL build a draft from ordered text and reasoning deltas, tool calls and results. Each authoritative `model.responded` message SHALL replace its corresponding draft. A terminal event SHALL stop streaming and refresh persisted messages; failed and cancelled outcomes SHALL remain visibly marked.

#### Scenario: Multi-step turn completes
- **WHEN** a turn streams assistant output, a tool call and a subsequent assistant response
- **THEN** the UI displays each step in order without duplicating authoritative messages
- **AND** replaces transient reconstruction with the stored transcript when the turn ends

#### Scenario: Failure or cancellation
- **WHEN** a turn fails or is cancelled
- **THEN** the UI displays its failure reason and detail or a cancellation marker respectively

### Requirement: Recover the event stream
The UI SHALL read authenticated SSE with fetch, parse split frames, LF and CRLF, heartbeat comments, multiline data, event and id fields, and retry dropped streams with exponential backoff and jitter from the last processed event id.

#### Scenario: Resume after a disconnect
- **WHEN** the stream drops after an event has been processed
- **THEN** the UI reconnects with `Last-Event-ID` and applies replay without duplicate output

#### Scenario: Events have expired
- **WHEN** the stream returns `410 events_expired`
- **THEN** the UI stops streaming, polls the turn until terminal and reloads messages and the outcome

#### Scenario: Reload during a turn
- **WHEN** a user opens or reloads a session with an active turn
- **THEN** the UI reattaches and rebuilds the draft from replayed events

### Requirement: Present errors and accessible states
The UI SHALL show problem title and detail with code in a details section, network errors with retry, and loading and empty states. It SHALL support keyboard controls, labelled inputs, dialog focus handling, responsive two-pane and drawer layouts, and system light and dark preferences. Streaming tokens SHALL NOT be announced individually; finished messages SHALL be announced.

#### Scenario: Network request fails
- **WHEN** a request fails due to a network error
- **THEN** a retryable banner is displayed

#### Scenario: Narrow viewport
- **WHEN** the viewport is narrow
- **THEN** the session list is available in a keyboard-operable drawer and the conversation remains usable

### Requirement: WebUI presents typed reasoning and generation
The UI SHALL render the refined role and part union, keep reasoning in a collapsed thinking block by default, and show available backend, model and token usage on assistant messages. Streamed deltas SHALL be rendered according to their part type.

#### Scenario: Reasoning and metadata
- **WHEN** a stored assistant reply includes reasoning and generation metadata
- **THEN** reasoning is collapsed by default and available generation details are displayed

### Requirement: Fragment login
The UI SHALL read a `#token=` login fragment, save the token and remove the fragment with history replacement before routing begins.

#### Scenario: Login link and reload
- **WHEN** a valid login link is opened and the page is reloaded
- **THEN** the application opens without a sign-in prompt and the token is absent from the address bar

### Requirement: Useful not-found views
An unknown app route SHALL show a page-not-found view; a `session_not_found` response SHALL show a session-not-found view. When signed in, each SHALL appear inside the shell and link to session navigation; when signed out, each SHALL offer sign-in. Each SHALL link to the session list when signed in and offer sign-in when signed out.

#### Scenario: Missing session
- **WHEN** a signed-in user opens a nonexistent session
- **THEN** the UI explains that it was not found and links to the session list
