# projects Specification

## Purpose

Projects give a workspace named groups for sessions and optionally supply a directory for project-local Skills.

## Requirements

### Requirement: Projects belong to one workspace

The system SHALL persist each project with an opaque identifier, one workspace identifier, a nonblank name, and an optional directory. A supplied directory SHALL resolve to an existing directory inside the owning workspace when recorded. Project identity SHALL be independent of its display name.

#### Scenario: A project survives reopening

- **WHEN** an internal caller records a project in a known workspace and the persistent store is reopened
- **THEN** reading the project returns the same identifier, workspace, name, and optional directory

#### Scenario: A project has no Git repository

- **WHEN** a caller records a project with no directory or with an ordinary directory inside its workspace
- **THEN** the project is valid and can be referenced by a session

#### Scenario: A directory resolves outside its workspace

- **WHEN** the requested directory is outside the owning workspace, including through a symbolic link
- **THEN** registration rejects the directory and does not persist the project

### Requirement: Sessions can reference one project

A session SHALL store at most one project reference. Internal session creation SHALL validate a supplied reference and its workspace compatibility before committing the session. Calls that omit the reference SHALL create a projectless session.

#### Scenario: Continuing a project session

- **WHEN** a session created with a project reference is read or resumed, including after reopening the persistent store
- **THEN** it retains that project reference and its existing agent reference and history

#### Scenario: A project conflicts with the session workspace

- **WHEN** creation supplies an unknown project or selects a project belonging to a different workspace from the supplied session context
- **THEN** creation fails without storing a session

#### Scenario: An existing database is upgraded

- **WHEN** a database containing sessions without project references is upgraded
- **THEN** those sessions are projectless and retain their identities, agent references, messages, authors, and turns
- **AND** the system does not infer membership from names, legacy labels, or directory configuration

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

### Requirement: Historical task links survive reassignment

Moving or detaching a session SHALL preserve all task associations, origin events and identifiers in both directions. Each card SHALL retain its owning project. Navigation SHALL resolve historical destinations independently of current session membership under existing access checks. Links SHALL grant no additional access or agent context.

#### Scenario: Move twice and detach

- **WHEN** a chat linked to A's task moves to B, gains a link to B's task and later becomes projectless
- **THEN** both task links open the correct original projects and each card still opens the same conversation after reload
- **AND** neither move modifies run history or duplicates links

#### Scenario: Navigate across projects

- **WHEN** a user opens A's linked task from a session now in B
- **THEN** the full board in A focuses the task and Back returns to the session in B
- **AND** the chat's compact panel and agent tools remain scoped to B

#### Scenario: Destination unavailable

- **WHEN** an owning board is disabled or a destination has been removed or is inaccessible
- **THEN** the system offers no active link to an unrelated replacement and exposes no inaccessible live content
- **AND** disabling and re-enabling a board preserves its historical links
