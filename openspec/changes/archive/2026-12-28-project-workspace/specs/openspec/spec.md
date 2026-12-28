## ADDED Requirements

### Requirement: Read OpenSpec on the project page

The project page SHALL offer OpenSpec when the server advertises openspec and the project has a directory and enabled support. It SHALL reuse the existing change list, artifact and task views, archive, compatibility notices and manual refresh across the available width without requiring a session. Actions that send text to a conversation SHALL be omitted here.

#### Scenario: Browse without a conversation

- **WHEN** the user opens a project change, selects an artifact and browses the archive
- **THEN** the content remains readable on wide and narrow screens and no session is created or selected
- **AND** a project change link restores the change on reload and Back returns to the previous view

#### Scenario: Keep session actions

- **WHEN** the same change is opened through its session panel link
- **THEN** the session context, live updates and eligible chat actions remain available

#### Scenario: No support

- **WHEN** support is unavailable or disabled for a project
- **THEN** its OpenSpec tab is absent and the project page issues no OpenSpec reads
