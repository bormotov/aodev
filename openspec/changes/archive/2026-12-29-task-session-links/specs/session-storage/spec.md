## ADDED Requirements

### Requirement: Stable identities across projects

Both stores SHALL enforce globally unique canonical task, project and session IDs within each resource kind across the deployment, independent of workspace or current membership. New links SHALL retain the owning project and canonical endpoints. Origin events SHALL have globally unique IDs and retain optional message references with their source session. No identity collision SHALL silently overwrite or redirect a link.

#### Scenario: Colliding IDs

- **WHEN** a generator repeats an ID in another project
- **THEN** the store allocates a fresh ID or rejects before mutation, preserving both existing resources and their links

#### Scenario: Upgrade scoped card IDs

- **WHEN** two legacy projects have the same local card ID
- **THEN** they acquire distinct global identities and old project-qualified links continue resolving the original cards
- **AND** dependent references and histories stay with their original project and an ambiguous legacy address never guesses its target

### Requirement: Durable links and origin events

Both stores SHALL keep a unique association per task and session and one event per accepted operation. Legacy launches SHALL backfill run events with original timestamps and available input message IDs. Missing messages SHALL leave a null reference. No unverified creation or take history SHALL be inferred.

#### Scenario: Upgrade and reopen

- **WHEN** a populated store with moved, active and deleted launch sessions is upgraded and reopened
- **THEN** links retain their original owners and timestamps, missing sessions stay unavailable, and runs, results and chat titles are unchanged
- **AND** reopening adds no duplicate events

#### Scenario: Delete a linked session

- **WHEN** the session is deleted
- **THEN** retained board history reports it as unavailable without live session metadata and cannot reconnect it to a future unrelated session

### Requirement: Atomic task association

The originating operation, association, provenance and eligible first title SHALL commit together. Take into chat SHALL include the accepted user message, turn admission and any backlog transition in this boundary. Duplicate retries SHALL reproduce the original acceptance without another action. The same rules SHALL apply in memory and after SQLite reopen.

#### Scenario: Admission failure

- **WHEN** turn admission rejects a busy chat, project mismatch or invalid recipients, or persistence fails before commit
- **THEN** no partial title, link, event, message, turn or card change remains

#### Scenario: Concurrent take

- **WHEN** another actor takes the card first
- **THEN** the second operation cannot replace the first taker and an accepted submission preserves the current workflow state
- **AND** a successful backlog transition invalidates stale pending edit proposals through normal card revision handling
