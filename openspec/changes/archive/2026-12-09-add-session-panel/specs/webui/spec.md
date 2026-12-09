# WebUI

## MODIFIED Requirements

### Requirement: Show a session's project

The conversation header SHALL show the current project name when the session has a project and the name is available, as a chip without a visible "Project" prefix and with "Project" as its tooltip title. When the server supports the session panel and at least one panel tab is available for the session, the header SHALL offer a control beside the project name that opens and closes the panel. A failed project lookup SHALL leave the transcript and composer usable, and projectless or legacy sessions SHALL remain usable.

#### Scenario: Open a session after a project rename

- **WHEN** a session has a project and the API returns its renamed record
- **THEN** the header shows the current name and the session retains its project association

#### Scenario: The project cannot be resolved

- **WHEN** the session identifies a project but the UI cannot resolve its name
- **THEN** the header indicates that project information is unavailable and the user can continue the session

#### Scenario: Identify the project without a label

- **WHEN** the header shows a resolved project name
- **THEN** it omits a visible "Project" prefix
- **AND** the project name reveals "Project" as its tooltip title

#### Scenario: Open the project board from the header

- **WHEN** a session's project has its Kanban board enabled and the server supports boards and the session panel
- **THEN** the header shows a panel control after the project name
- **AND** activating it opens the panel on the session's stored tab or the first available tab

#### Scenario: The project board is unavailable

- **WHEN** the project's board is disabled, or the server does not support boards or the session panel
- **THEN** the header shows no panel control
- **AND** the project name remains visible

#### Scenario: Close the panel from the header

- **WHEN** the panel is open and the user activates the panel control again
- **THEN** the panel closes and the session keeps its selected tab
