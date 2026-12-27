## ADDED Requirements

### Requirement: Expandable project rows

Each project heading SHALL be a top-level sidebar row with a separate keyboard-operable disclosure exposing its expanded state. Session roots SHALL be indented one level under it, retaining existing tree nesting, age sections and ordering. Project names SHALL be inert. No project SHALL remain a final group with its own disclosure and no project actions.

#### Scenario: Collapse independently

- **WHEN** a user collapses an initially expanded project
- **THEN** only its descendants and age controls disappear, leaving the active conversation and other groups unchanged
- **AND** expanding it restores the previous older-session visibility

#### Scenario: Search through collapsed groups

- **WHEN** a loaded session in a collapsed group matches the filter
- **THEN** the matching path is temporarily visible
- **AND** clearing the filter restores the previous disclosure states

### Requirement: Independent project actions

A resolved project row SHALL retain the existing New chat action under its current eligibility rules and offer Project settings in its overflow menu. It SHALL show a disabled button matching the conversation header board icon only when the server supports the board and the project reports `board_enabled: true`. Each control SHALL have an accessible name identifying the project.

#### Scenario: Empty or collapsed project

- **WHEN** the user opens Project settings on a collapsed project or one without sessions
- **THEN** the existing Projects editor opens for that project without toggling the row or creating a session

#### Scenario: Board enabled

- **WHEN** an enabled project is shown
- **THEN** its board button is visible and disabled, with no navigation, panel action or board request
- **AND** clicking the project name also does nothing

#### Scenario: Board unavailable

- **WHEN** the board is off, unsupported or its state is unknown
- **THEN** the row contains no board button
