# Spec Delta

## MODIFIED Requirements

### Requirement: Startup and shutdown reconcile running turns

At startup, turns left running by a previous process without a durable user-input continuation SHALL be recorded as failed with reason `server_restarted`. During shutdown, new turns SHALL be refused, running turns without such a continuation cancelled within a grace period and recorded as failed with reason `server_shutdown`. The runner SHALL preserve durable user-input continuations at shutdown and restore them at startup. After a configured wait the process MUST exit even if a backend has not stopped.

#### Scenario: Orphaned turn is failed

- **WHEN** the server starts and the store holds an interrupted running turn without a durable user-input continuation
- **THEN** that turn is recorded as failed with reason `server_restarted`

#### Scenario: Graceful shutdown

- **WHEN** the server shuts down while a turn runs without a durable user-input continuation
- **THEN** the turn is recorded as failed with reason `server_shutdown`
- **AND** the process exits within the grace period

#### Scenario: A user-input wait survives server shutdown

- **WHEN** the server shuts down with a durable user-input continuation
- **THEN** shutdown preserves the continuation and exits within the grace period
- **AND** startup restores the wait or schedules the continuation if its answer already committed
