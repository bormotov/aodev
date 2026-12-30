# Spec Delta

## ADDED Requirements

### Requirement: Request one attached Skill in the shared Run dialog

On task-run-skill servers both board views SHALL offer an optional searchable Skill picker for exactly one agent on task, bug, feature and improvement. It SHALL default to None for each new launch, show only effectively attached choices for the project, agent and selected session roles, distinguish same-name choices and show the selected description. Group runs and Ideas, Review and Debate SHALL keep their existing controls and omit the selection.

#### Scenario: Change participants or roles

- **WHEN** the user changes the agent or session roles while a choices request is in flight
- **THEN** the dialog discards obsolete responses and prevents submission of an unverified choice
- **AND** switching to a group or scenario clears the selection without altering the chosen participants

#### Scenario: Choose a Skill from either board

- **WHEN** a user selects a Skill and confirms a valid single-agent run from Project view or Session view
- **THEN** the new chat opens with the Skill request and the same card can subsequently run with None or another Skill
- **AND** the original conversation, agent configuration and card content remain unchanged

#### Scenario: Unavailable selection

- **WHEN** selection becomes invalid or choices cannot be refreshed
- **THEN** the user can retry or explicitly choose None without silently launching a different request
- **AND** a plain launch with no selection does not depend on a successful choices read

#### Scenario: Older server

- **WHEN** the server lacks task-run-skill
- **THEN** the dialog makes no choices request, offers no picker and uses the existing launch payload

### Requirement: Skill request remains ordinary conversation text

A selected Skill SHALL affect the visible opening user message and launch provenance only. The agent SHALL retain its ordinary Skill catalog, permissions, tool access and discretion to call load_skill. The system SHALL NOT force a load, inject instructions into later turns, pin a Skill during compaction or grant extra access. Existing task history and direct relation references SHALL follow their usual context rules.

#### Scenario: Continue with another Skill

- **WHEN** the initial message requests Explore and a later turn calls for Propose
- **THEN** the agent can use any normally available Skill, including Propose, without a mode change or special override
- **AND** no launch-specific instruction is reapplied after compaction or restart

### Requirement: Preserve the requested Skill in history

Run and result history SHALL identify the requested Skill by its launch-time name and qualified reference, independently of actual tool calls. Both board views SHALL show the captured name with the corresponding launch and terminal outcome when present. Plain launches, older records and unrelated workers SHALL show no inferred Skill.

#### Scenario: Concurrent runs and later changes

- **WHEN** two runs on one card request different Skills and end in reverse order
- **THEN** each result retains its own request even after rename, removal, restart or deletion of the conversation
- **AND** completed, failed and cancelled outcomes use the same association

#### Scenario: No tool call

- **WHEN** the agent never loads the requested Skill or loads another Skill
- **THEN** history still identifies what the user requested and makes no claim that it was executed

## MODIFIED Requirements

### Requirement: User-initiated card run

Only an explicit human start SHALL create a run. The server SHALL validate board availability, access, nonblank description, current type and eligible memberships. Each run SHALL open a fresh project session with the confirmed members and send the unchanged description as the first user message, prefixed only when a Skill is requested. With task-result-history a run starts one worker in In progress. Legacy runs retain the column.

#### Scenario: Confirm a launch

- **WHEN** a user confirms a valid group launch
- **THEN** the new chat opens with the confirmed group and one shared initial user message containing the description
- **AND** the source chat retains its membership and transcript

#### Scenario: Missing description

- **WHEN** a description is absent, empty or whitespace only
- **THEN** the UI explains why launch is unavailable and the server rejects a direct start without substituting the title

#### Scenario: Unauthorized or invalid attempt

- **WHEN** an agent attempts a run, a board is disabled, the project is wrong or the roster is invalid
- **THEN** no session, message, history entry or board event is created
- **AND** agents have no board tool to start runs

#### Scenario: One literal opening message

- **WHEN** the user requests a Skill for an ordinary single-agent run
- **THEN** one visible user message contains the request, a blank line and the complete original description, preserving whitespace
- **AND** command syntax, mentions and substitutions in the description are not interpreted by the composer

#### Scenario: No Skill selected

- **WHEN** a user confirms without a Skill
- **THEN** the first message and task context are identical to the existing launch flow
