# Session Storage Spec Delta

## ADDED Requirements

### Requirement: User-input resolution remains identifiable

The store SHALL distinguish an unknown request from a previously resolved request in the same session, including after restart. An answer or dismissal SHALL atomically record resolution, append the linked tool result and make the continuation ready. Cancellation SHALL invalidate pending input atomically with the turn transition. The store SHALL retain sufficient resolution identity while the session exists.

#### Scenario: A retry follows resumption and restart

- **WHEN** the accepted result has been handed back to the turn and the service restarts
- **THEN** a retry for that request remains distinguishable from an unknown request
- **AND** the retry cannot append another tool result

#### Scenario: Answer, dismissal and cancellation compete

- **WHEN** resolution attempts contend for the same pending request
- **THEN** at most one answer or dismissal commits a continuation result
- **AND** a terminal turn cannot be revived
- **AND** a stale request cannot act on a subsequent wait in the same turn
