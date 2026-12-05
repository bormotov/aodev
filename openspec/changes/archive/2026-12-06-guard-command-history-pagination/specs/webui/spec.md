# Spec Delta

## ADDED Requirements

### Requirement: Stop command history pagination on a repeated cursor

The WebUI SHALL stop a command history load before requesting a continuation cursor already used in that load. It SHALL show the command history load error and offer a retry from the first page.

#### Scenario: A continuation cursor repeats during a load

- **WHEN** a command history page returns a continuation cursor already used during that load
- **THEN** the WebUI stops fetching pages for the load and shows the command history error with the retry action
- **AND** any previously loaded history and live command updates remain visible

#### Scenario: Retry after a repeated cursor

- **WHEN** the user retries the load and the server returns pages with distinct continuation cursors followed by a final page
- **THEN** the WebUI loads the history starting from the first page, renders the completed result, and clears the history error

### Requirement: Open event streams with fresh HTTP responses

The WebUI SHALL bypass the browser HTTP cache when opening an SSE connection, including reconnects and recovery after expired replay.

#### Scenario: A browser has cached an expired session replay response

- **WHEN** the WebUI opens the session event stream without a replay cursor
- **THEN** the browser requests a fresh response from the server
- **AND** the cached expiry response does not trigger another command history refresh
