## MODIFIED Requirements

### Requirement: Project-bound agent tools and guidance

Eligible turns on an enabled project board SHALL offer inspect, add, take and finish tools and their existing on-demand guides when installed. Interactive turns with one-use edit review SHALL also offer project_board_update and the installed editing guide. Guidance SHALL expose current labels and allowed moves. Tools SHALL operate only on the session's project.

#### Scenario: Load guidance after a rename

- **WHEN** an agent loads the board guide for a project whose In progress column was renamed
- **THEN** the guide and its referenced board context identify the renamed destination and the allowed next move using the same workflow as the tools

#### Scenario: Ineligible turn

- **WHEN** a turn has no stored project, belongs to a project with the board off, or runs with tools disabled
- **THEN** it receives no board tools or automatic board Skill offers

#### Scenario: No review channel

- **WHEN** a turn cannot request and receive an authenticated one-use review
- **THEN** it receives no edit tool or automatic editing Skill offer and other eligible board tools remain available

## ADDED Requirements

### Requirement: Agent-selected type on creation

`project_board_add` SHALL accept optional `task_type` using the same supported types and capability rules as HTTP creation. Omission SHALL mean task. Creation SHALL retain existing authorization and retry rules without introducing an edit approval.

#### Scenario: Create and retry

- **WHEN** a tool creates a bug and repeats the same creation ID and inputs
- **THEN** both calls identify one backlog card of type bug
- **AND** changing only the effective creation type with that ID yields a creation conflict

#### Scenario: Unsupported type

- **WHEN** a requested type is unknown or its scenario capability is absent
- **THEN** creation and editing reject it before mutation or an approval prompt

### Requirement: Propose a scoped card edit

`project_board_update` SHALL require nonblank card_id and reason and at least one effective change among title, description and task_type. Title MUST be nonblank text, description text or null to clear, and task_type a supported type. Omitted fields SHALL be preserved. Unknown fields SHALL be rejected. Valid calls SHALL request one-use review before changing the card.

#### Scenario: Partial edit in any column

- **WHEN** the user approves a fresh description-only proposal in Backlog, In progress or Done
- **THEN** only the description changes, retaining identity, title, type, column, taker, earlier sessions, launch inputs and results
- **AND** reason remains in the review record and never becomes card content

#### Scenario: Invalid proposal

- **WHEN** a call is empty, unchanged, malformed, targets an inaccessible card or supplies an extra field such as confirmed
- **THEN** it fails without a pending request, board change or event

### Requirement: Board editing guidance

The bundled editing-project-board-card Skill SHALL instruct agents to inspect the current card, preserve unrelated requirements, send only changed fields and summarize the relevant dialogue as a short explanatory phrase in the user's language for reason. The board overview and creation guides SHALL explain edit eligibility and supported type selection respectively.

#### Scenario: Respect user control

- **WHEN** the agent loads editing guidance
- **THEN** it explains that chat assent cannot authorize writes, denial ends that attempt and a conflict requires rereading and reconsidering before a fresh proposal
- **AND** it discourages repeating denied requests without new user direction
