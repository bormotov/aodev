# Spec Delta

## MODIFIED Requirements

### Requirement: Conversation identity and details

The conversation header SHALL show the editable title or a muted dash, available participant names as chips, the available session backend, message count and last activity. It SHALL identify the configured agent by its session participant label when available, with the session's agent ID as fallback. Its menu SHALL offer Rename, Copy session ID, Details and Delete. Details SHALL show the session ID with a copy action, creation and last-activity timestamps, and available participant and current resolved agent configuration data.

#### Scenario: Rename and inspect a conversation

- **WHEN** the user activates the title or chooses Rename from the header menu
- **THEN** the title becomes editable in place and a successful save updates both header and list

#### Scenario: Open conversation details

- **WHEN** the user opens Details from the header menu
- **THEN** a popover shows the session ID, full timestamps and any available current backend, model setting, system prompt, maximum steps and participant information
- **AND** it shows the configured agent's ID when supplied

#### Scenario: Identify the configured agent among participants

- **WHEN** the session names multiple participants and supplies an agent ID
- **THEN** the header identifies the agent by the label of the agent participant with that ID, or by the ID if the label is absent

#### Scenario: An agent changes after a conversation starts

- **WHEN** a user opens or refreshes an existing session after its agent is edited or archived
- **THEN** the session still identifies the configured agent and Details shows its current resolved configuration and attached Skills
- **AND** the next turn uses that current configuration

#### Scenario: Participant data unavailable

- **WHEN** the API supplies configuration without participant identity
- **THEN** the UI omits participant names and uses a generic composer placeholder

#### Scenario: Delete from the header

- **WHEN** the user selects Delete in the header and confirms
- **THEN** successful deletion removes the session from the list and navigates away from its route

#### Scenario: Configuration changes while a turn is running

- **WHEN** an agent is edited while a turn is running and the session details are refreshed
- **THEN** the details show the current agent values
- **AND** the running turn remains unaffected
