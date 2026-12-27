## ADDED Requirements

### Requirement: Reassign one session

The system SHALL persist assignment, reassignment and removal of a single session's project in its authorized workspace. Moves SHALL preserve identity, history, participants, branch and delegation relationships and every other session's membership. Subsequent turns and project-scoped reads SHALL use the current membership under existing access checks.

#### Scenario: Reopen a moved branch

- **WHEN** a user moves a branch from A to B and reopens it after restart
- **THEN** it belongs to B with the same history boundary, while its parent and siblings remain in A
- **AND** it appears under B even when its parent is loaded under A

#### Scenario: Leave a project

- **WHEN** a session loses its project
- **THEN** later turns receive no project-specific context, board tools or project Skills through the old membership
- **AND** its old project no longer counts it as a member for deletion checks

#### Scenario: Preserve project-owned work

- **WHEN** a completed board launch session moves to another project
- **THEN** the source card retains its historical run and saved results, subject to existing access checks
- **AND** the destination gains no ownership of or access to those resources through the move

#### Scenario: Race with work

- **WHEN** a move overlaps a turn or scenario executing in that session
- **THEN** either the move commits before work starts and work uses the new context, or the move fails while work is active without changing membership
