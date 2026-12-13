# Spec Delta

## ADDED Requirements

### Requirement: Session backend failure history
Servers advertising `session-backend-errors` SHALL expose `listSessionBackendErrors` at `GET /sessions/{session_id}/backend-errors` under message history authorization. It SHALL return only failed turns with reason `backend_error` in stable completion order using standard limit, opaque cursor, items and next_cursor semantics. Existing message and event formats SHALL remain unchanged.

#### Scenario: Recover a failed turn
- **WHEN** an authorized client reads history after event expiry
- **THEN** the entry includes turn_id, reason, safe human-readable detail, finished_at, nullable after_message_id and available error_kind and source matching the turn
- **AND** the anchor identifies a visible message or is null when no anchor is available

#### Scenario: Unsafe diagnostic
- **WHEN** a stored failure contains credentials, raw provider payloads, prompts or tool arguments
- **THEN** history excludes that material and supplies a safe explanation even when the original detail cannot be reused

#### Scenario: Page across mixed outcomes
- **WHEN** two backend failures surround a cancellation, a tool failure and a successful turn and the client follows pages of size one
- **THEN** it receives each backend failure once in order and no other outcomes

#### Scenario: Access isolation
- **WHEN** a caller lacks session access or requests an unknown session
- **THEN** the response follows listMessages authorization and missing-session rules and exposes no failure data
