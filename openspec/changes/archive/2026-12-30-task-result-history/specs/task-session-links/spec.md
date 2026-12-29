## MODIFIED Requirements

### Requirement: Take into chat

An explicit user action SHALL submit the card title followed by two line breaks and its description as one literal user message in the existing project conversation. With no nonblank description, submit the title alone. The action SHALL bypass composer transformations, slash commands, mention routing and scenario launch. Normal turn eligibility and recipient selection SHALL apply.

#### Scenario: Begin backlog work

- **WHEN** Take into chat succeeds on a backlog task
- **THEN** the card moves to In progress with the user as taker, the current session gains a take_into_chat event with the submitted message ID and the chat starts its normal response
- **AND** no new session or launch is created

#### Scenario: Revisit existing work

- **WHEN** a user takes an In progress or Done card into the chat
- **THEN** the literal message is submitted and the original taker is preserved
- **AND** a deliberate second submission adds a message and origin event to the same association
- **AND** with task-result-history each fresh admission starts one worker in In progress, while legacy submissions preserve the column

#### Scenario: Commands in task text

- **WHEN** the card starts with a slash command and contains mentions, substitutions or formatting
- **THEN** the stored user message contains the literal text and no command, implicit recipient change or expansion occurs

#### Scenario: Finish shared chat work

- **WHEN** the user or an eligible agent in the receiving chat finishes the Take into chat worker
- **THEN** one result is recorded against the shared worker with the actual finisher as author
- **AND** a second finish cannot consume another worker or alter the existing link

#### Scenario: Replay a literal submission

- **WHEN** the same admitted request is retried after a lost response
- **THEN** no second message, worker or link event is created
- **AND** the initial history snapshot remains separate from literal user text
