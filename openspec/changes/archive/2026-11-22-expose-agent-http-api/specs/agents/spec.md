# Spec Delta

## ADDED Requirements

### Requirement: Agent records can be listed with cursor pagination

The store SHALL list agent records in ascending opaque ID order with a bounded page size and opaque continuation cursor. The listing SHALL include archived records and support continuation if a previously returned agent is updated or archived.

#### Scenario: An archived agent appears in the list
- **WHEN** an agent is archived and the agent listing is retrieved
- **THEN** the agent is returned with its archived state

#### Scenario: An update between pages preserves ordering
- **WHEN** an agent on the first page is renamed or archived before the next page is read
- **THEN** the next page starts after the last ID of the first page

### Requirement: Managed agent names are checked atomically

Creating an agent through managed operations or assigning a different active name SHALL conflict if another active agent has the same name after trimming surrounding whitespace. Name comparison SHALL be case-sensitive. The check and write SHALL be atomic. Existing names and implicit inline provisioning SHALL remain compatible with stored history.

#### Scenario: Two managed creates race for an active name
- **WHEN** two managed creates request the same currently unused name concurrently
- **THEN** one succeeds and the other reports a conflict

#### Scenario: Archival releases a name
- **WHEN** the only active agent with a name has been archived
- **THEN** a new agent can use that name and receives a different ID

#### Scenario: Existing agents carry the same legacy name
- **WHEN** existing records share a name and one is updated without changing its name
- **THEN** the update can proceed and both existing IDs are preserved
