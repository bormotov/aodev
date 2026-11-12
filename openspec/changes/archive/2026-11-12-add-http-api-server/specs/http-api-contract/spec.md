# Spec Delta

## ADDED Requirements

### Requirement: Additional problem codes cover routing and payload failures
The contract SHALL define problem codes `not_found` (404), `method_not_allowed` (405), `payload_too_large` (413) and `unsupported_media_type` (415) in addition to the existing codes, so implementations can report routing and payload failures without inventing codes outside the contract.

#### Scenario: Routing failure uses an existing code
- **WHEN** a request targets an unknown path
- **THEN** the problem document carries `not_found`

#### Scenario: Payload failure uses an existing code
- **WHEN** a request body exceeds the limit or has an unsupported content type
- **THEN** the problem document carries `payload_too_large` or `unsupported_media_type` respectively

### Requirement: Documented failure reasons include runner limits and shutdown
The contract SHALL document `event_limit_exceeded` and `server_shutdown` among the reasons a failed turn may carry, so a turn failed by the runtime rather than the loop still reports a known reason.

#### Scenario: Runtime failure reason is documented
- **WHEN** a turn fails because it exceeded the event cap or the server shut down
- **THEN** its reason is `event_limit_exceeded` or `server_shutdown`
- **AND** clients that do not know the reason tolerate it

### Requirement: Validation problems may list offending fields
The Problem schema SHALL allow an optional `errors` extension member carrying a list of offending field names or locations, so a validation failure can be actionable without leaving the contract.

#### Scenario: Validation problem lists fields
- **WHEN** request validation rejects one or more fields
- **THEN** the problem document may include an `errors` list naming them
- **AND** the document still validates against the Problem schema

### Requirement: createSession defaults max_steps when omitted
`createSession` SHALL accept a body without `max_steps` and use the default of eight, matching the CLI default, instead of rejecting the request as incomplete.

#### Scenario: Omitted max_steps uses the default
- **WHEN** a session is created without `max_steps`
- **THEN** the stored agent snapshot uses eight

### Requirement: A null title clears the session title
A merge patch to a session SHALL treat `title: null` as clearing the title to the empty string, so a client can remove a title without a separate operation.

#### Scenario: Null clears the title
- **WHEN** a session with a title receives a merge patch with `title: null`
- **THEN** the stored and returned title is empty
