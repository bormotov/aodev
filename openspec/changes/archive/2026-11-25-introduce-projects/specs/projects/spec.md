# Projects Spec Delta

## Purpose

Projects give a workspace named groups for sessions and optionally supply a directory for project-local Skills.

## ADDED Requirements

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
