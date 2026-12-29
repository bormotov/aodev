## MODIFIED Requirements

### Requirement: Show a session's project

The conversation header SHALL link the resolved project chip to its project page, keeping the Project tooltip and no visible prefix. Linked task icons SHALL follow the project and precede the existing panel toggle. Offer the toggle when session-panel and an eligible tab are available. Missing project details, projectless chats and older servers SHALL leave the conversation usable.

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

- **WHEN** the board is unavailable and no other panel tab is available, or the server does not support the session panel
- **THEN** the header shows no panel control
- **AND** the project name remains visible

#### Scenario: Close the panel from the header

- **WHEN** the panel is open and the user activates the panel control again
- **THEN** the panel closes and the session keeps its selected tab

## ADDED Requirements

### Requirement: Navigate linked tasks from chat

With task-session-links the header SHALL show up to three linked task type icons and a +N menu for remaining tasks, omitting the group for zero. Hints and accessible labels SHALL identify each task's title, current status and link origins. The menu SHALL list all linked tasks. Projectless chats SHALL retain task navigation.

#### Scenario: Open in context

- **WHEN** a user selects a task belonging to the current project with an eligible board panel
- **THEN** the panel opens on that card while the draft and current conversation remain intact

#### Scenario: Historical or external task

- **WHEN** the target belongs to a different project, the session has no project or the panel is unsupported
- **THEN** the link opens the owning project's full board focused on the card
- **AND** Back restores the same chat and reload preserves the destination

#### Scenario: Many tasks

- **WHEN** a session has five distinct linked tasks
- **THEN** the header shows three task icons and +2, and the keyboard-accessible menu provides access to all five with origin and status information

### Requirement: Tasks in project Sessions

On supporting servers the project Sessions table SHALL include a Tasks column with direct links to the corresponding full project boards. A single link SHALL show the task type icon with the type name as the icon title before the task title. Multiple links SHALL use the header's compact icon and overflow pattern. No links SHALL leave an empty cell.

#### Scenario: Cross-project row

- **WHEN** a listed chat in B has links to tasks in A and B
- **THEN** selecting each task focuses its correct board and selecting the conversation still opens the chat
- **AND** overlays and links work by keyboard and touch without triggering the row action
