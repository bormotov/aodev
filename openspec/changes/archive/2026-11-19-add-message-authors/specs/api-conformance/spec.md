# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers viewer, authors, and participants

The black-box suite SHALL exercise `getMe`, validate author fields in message responses and events, verify session participant coverage, and check that turn input rejects client-supplied authorship.

#### Scenario: Authored tool turn

- **WHEN** the suite calls `getMe` and runs the deterministic tool turn
- **THEN** the input author matches the viewer and assistant authors match the configured agent participant
- **AND** the returned content identifies a tool distinct from the calling agent
- **AND** the result links to the streamed call by id and its author matches the persisted message
- **AND** the session's participants include all authors exactly once after the suite reads history across multiple pages

#### Scenario: Client-supplied author

- **WHEN** the suite submits turn input with an `author` field
- **THEN** it observes `400 validation_error`

#### Scenario: Protected viewer endpoint

- **WHEN** the suite targets a bearer-protected deployment
- **THEN** it verifies that invalid or missing credentials for `getMe` receive `401 unauthorized`
