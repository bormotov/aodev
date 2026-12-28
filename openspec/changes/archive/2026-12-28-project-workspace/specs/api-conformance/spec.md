## ADDED Requirements

### Requirement: Verify linked session summaries over HTTP

The HTTP-only suite SHALL gate summary checks on project-board-session-summaries, check its capability dependencies and validate board, single-card and history responses against the contract. Existing board and run coverage SHALL remain independent of summary support.

#### Scenario: Counts, priority and freshness

- **WHEN** a fixture starts with an empty card and creates more than three linked sessions including controlled active work and, with user-input, a waiting session
- **THEN** the suite verifies zero and populated counts, three-entry priority order, matching card reads and complete newest-first history
- **AND** it verifies current titles and activity after rename and completion without changing launch times

#### Scenario: Removed or moved sessions

- **WHEN** the suite moves a session where supported and deletes a linked session
- **THEN** it verifies historical association and unavailable entries without live session details
- **AND** requests under another project or a disabled board disclose no summaries

#### Scenario: Compatibility

- **WHEN** the server supports board runs without summaries
- **THEN** the suite continues to exercise board and launch history operations without requiring summary fields
