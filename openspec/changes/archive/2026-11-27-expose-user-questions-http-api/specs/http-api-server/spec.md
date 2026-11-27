# HTTP API Server Spec Delta

## ADDED Requirements

### Requirement: The server binds HTTP input to the initiating viewer

Eligible interactive HTTP turns SHALL bind pending requests to the authenticated viewer identity used for the turn's user message. Session waiting state, pending discovery, input events and mutations SHALL respect that binding and the session and turn association. Requests SHALL use the existing authentication and authorization path.

#### Scenario: The caller is ineligible or the path names another session

- **WHEN** a different viewer or a request with a mismatched session and turn attempts access
- **THEN** the server discloses no pending question or option data through those input operations or events
- **AND** it neither resolves the request nor resumes the turn

### Requirement: Turn cancellation can end a suspended HTTP turn

The server SHALL route `cancelTurn` on a waiting turn through durable cancellation, release the session and invalidate its pending request. It SHALL publish the existing terminal cancellation event and preserve the original request in history.

#### Scenario: Cancel a suspended turn over HTTP

- **WHEN** the user invokes `cancelTurn` while a question is pending
- **THEN** the turn becomes cancelled, pending discovery is empty and `waiting_for_user` is false
- **AND** a subsequent answer or dismissal returns `409 user_input_not_pending`
- **AND** the turn stream closes following `turn.cancelled`
