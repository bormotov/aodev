# Spec Delta

## MODIFIED Requirements

### Requirement: Send and cancel turns
Enter SHALL submit nonempty composer text, Shift+Enter SHALL insert a newline, and sending SHALL be disabled during an active turn. A per-turn backend override SHALL be optional. Stop SHALL request cancellation and reflect the actual returned or streamed outcome. When a submitted message or chat command is accepted and the input is cleared, the textarea SHALL return to its one-line resting height, including when it was expanded by pasted multi-line text.

#### Scenario: Submit a turn
- **WHEN** a turn is accepted
- **THEN** the user message appears immediately, is reconciled by its returned id, and streaming begins

#### Scenario: Busy session on send
- **WHEN** sending returns `409 session_busy`
- **THEN** the UI obtains the active turn from the session and attaches to it without presenting the unsent text as stored

#### Scenario: Use the compact composer
- **WHEN** the conversation composer is empty
- **THEN** the textarea occupies one line plus padding and has an accessible name
- **AND** it grows to about eight lines as the user types, then scrolls internally
- **AND** an accessible Send icon remains visible inside the control whether or not there is a draft
- **AND** during an active turn, the Send icon is replaced by an accessible square Stop icon
- **AND** the Stop icon uses the same red danger color treatment as Cancel actions in settings forms

#### Scenario: Reset height after sending pasted text
- **WHEN** a user pastes and submits multi-line text and the server accepts the message or command
- **THEN** the input is cleared and the textarea returns to its one-line resting height
