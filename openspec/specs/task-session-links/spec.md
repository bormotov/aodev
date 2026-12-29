# task-session-links Specification

## Purpose

Keep tasks and conversations mutually discoverable throughout their history, including work started outside a board launch.

## Requirements

### Requirement: One association with multiple origins

The system SHALL support many cards per session and many sessions per card. Each pair SHALL appear once in either direction with all successful origin events. Each event SHALL record its origin, timestamp and the originating message_id when available. Origins SHALL be run, creation, take and take_into_chat. Only Run SHALL create launch history.

#### Scenario: Plan several tasks

- **WHEN** an agent creates two tasks and later takes one in the same conversation
- **THEN** that session links to both cards and the taken card links back to it once with creation and take events
- **AND** neither tool starts a run or submits an additional chat message

#### Scenario: Multiple conversations

- **WHEN** a user runs an existing task twice after discussing it in its creation chat
- **THEN** the card shows three conversations, two run events with their input message IDs and two separate launches
- **AND** inspecting, editing or finishing a card alone creates no link

### Requirement: First task names a default conversation

A newly launched session SHALL take the task title at launch. The first successful association in a previously unlinked chat with its untouched default title SHALL copy the current task title once. Later associations and task renames SHALL leave the chat title unchanged. Explicitly named or deliberately cleared titles SHALL be preserved.

#### Scenario: Concurrent task creation

- **WHEN** two agents create tasks in a default chat
- **THEN** the first committed association supplies its title and both tasks remain linked

#### Scenario: User-controlled title

- **WHEN** a user has renamed or explicitly cleared a chat before its first link
- **THEN** associating a task leaves that choice unchanged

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
