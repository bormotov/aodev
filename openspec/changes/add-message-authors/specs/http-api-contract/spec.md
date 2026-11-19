# Spec Delta

## ADDED Requirements

### Requirement: Message responses expose author identities

Each transcript message returned by the v1 API SHALL include an `author` with `kind` and `id`. This includes messages embedded in turn events. Clients MUST treat the pair as identity, tolerate unfamiliar kinds, and treat ids as opaque. Tool ids SHALL distinguish sources. Existing request shapes, message roles, and call linkage SHALL be preserved.

#### Scenario: Author is present in history and in events

- **WHEN** an assistant or tool message appears in an event and in session history
- **THEN** both representations have the same author identity
- **AND** a tool result remains linked by `tool_call_id`

#### Scenario: Client submits an author

- **WHEN** a client adds an `author` field to turn input
- **THEN** the API returns `400 validation_error`

### Requirement: Session responses expose derived participants

Every v1 session representation SHALL include `participants`, containing the configured agent when present and every distinct persisted author. Entries SHALL carry `kind` and `id` and include `label` where known. Participants SHALL cover the complete persisted history independently of message pagination.

#### Scenario: Newly created session

- **WHEN** a session is created with an agent and no messages
- **THEN** its participants contain that agent

#### Scenario: Repeated authors

- **WHEN** the same author appears on multiple message pages
- **THEN** the session contains one participant for that identity

### Requirement: The viewer operation returns the current participant

The API SHALL expose `GET /v1/me` with operation id `getMe`. It SHALL use bearer security and return the resolved current human as a participant. Its identity SHALL match that used for user messages submitted by that viewer.

#### Scenario: Viewer with valid credentials

- **WHEN** the viewer calls `getMe` on a deployment requiring authentication and provides valid credentials
- **THEN** the API returns `200` with the current participant

#### Scenario: Missing or invalid credentials

- **WHEN** the viewer calls `getMe` on a deployment requiring authentication without valid credentials
- **THEN** the API returns `401 unauthorized` with a bearer challenge
