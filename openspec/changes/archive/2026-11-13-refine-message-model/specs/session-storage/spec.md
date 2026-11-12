# Spec Delta

## ADDED Requirements

### Requirement: Typed message data is durable
Both stores SHALL preserve ordered content parts and optional assistant generation metadata. An unrecognized stored part SHALL round-trip unchanged, including its type and data, and MUST NOT be sent to a backend.

#### Scenario: Unknown part survives
- **WHEN** an unknown part is read and written again
- **THEN** its JSON object is preserved unchanged

### Requirement: Rebuilding a message table requires a backup
Before migrating an existing file database by rebuilding the messages table, the store SHALL create a consistent backup next to it named `<name>.bak-<old version>`. If backup cannot be created and verified, migration MUST NOT start. Migration SHALL atomically convert each content string into a text part and retain ids, ordering, timestamps and role-compatible data.

#### Scenario: Backup failure
- **WHEN** the pre-migration backup fails
- **THEN** opening fails and the original database remains unchanged

#### Scenario: Existing database migration
- **WHEN** a previous-version database is migrated
- **THEN** all messages remain readable with one equivalent text part
- **AND** a restorable backup contains the pre-migration database

#### Scenario: Legacy rows violate new role invariants
- **WHEN** a legacy row contains fields incompatible with its role
- **THEN** migration discards the incompatible fields and reports counts without message content
- **AND** stored system messages, unknown roles and tool messages lacking a call id become user messages retaining their text, ids, timestamps and order
- **AND** the pre-migration backup preserves the original rows
