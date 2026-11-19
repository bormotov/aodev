# Spec Delta

## ADDED Requirements

### Requirement: The server uses one source of viewer identity

The server SHALL resolve the same human identity for `getMe` and accepted turn input. The local implementation SHALL use one stable implicit human after bearer validation or when auth is disabled. The participant id SHALL be independent of token material.

#### Scenario: Local unauthenticated mode

- **WHEN** the server runs with authentication disabled and accepts a turn
- **THEN** `getMe` and the stored user message report the same identity

#### Scenario: Token rotation

- **WHEN** a deployment rotates its bearer credential
- **THEN** an authenticated request using the effective credential sees the same viewer identity

### Requirement: Session responses reflect all stored authors

The server SHALL derive participants from the session's stored agent and committed message authors for create, list, get, and update responses. It SHALL deduplicate by kind and id and attach known labels.

#### Scenario: Participant coverage across session representations

- **WHEN** a session with user, assistant, and tool messages is retrieved, listed, or renamed
- **THEN** each representation includes every persisted author and the configured agent
- **AND** a participant appears once even when it authored several messages
