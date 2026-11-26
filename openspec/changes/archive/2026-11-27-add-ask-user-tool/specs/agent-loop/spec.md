# Spec Delta

## MODIFIED Requirements

### Requirement: The domain exposes a turn record and a turn store

The domain SHALL define a `Turn` record with an opaque id, session id, status, optional failure reason, error kind and detail, backend id, input message id, and start and finish timestamps. It SHALL define a turn store interface to create, finish, fetch, find the active turn for a session and mark orphaned running turns as failed. A turn with a durable user-input continuation SHALL remain active while waiting for an answer or for its accepted answer to be handed back to execution. Orphan reconciliation SHALL preserve those continuations. Turn identifiers and the interface MUST remain store-agnostic.

#### Scenario: Turn record carries its outcome

- **WHEN** a turn is fetched after finishing
- **THEN** it carries one terminal status, its timestamps and the input message id

#### Scenario: Active turn lookup

- **WHEN** a session has a running turn
- **THEN** the turn store returns that turn as the session's active turn

#### Scenario: Orphan reconciliation

- **WHEN** the store is asked to mark running turns as orphaned
- **THEN** every running turn without a durable user-input continuation becomes failed with the given reason
- **AND** a durably suspended turn remains active

#### Scenario: Waiting turn lookup

- **WHEN** a session is waiting for user input
- **THEN** active-turn lookup returns that same turn
