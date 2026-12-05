# Spec Delta

## ADDED Requirements

### Requirement: Discover commands in the chat composer
For a session on a server advertising `session-commands`, a single leading slash SHALL open a keyboard-accessible list of that session's effective commands. The list SHALL filter by command-name prefix as the user types and display each command's kind icon, name, source layer, and any available description and argument hint.

#### Scenario: Find a scoped or nested command
- **WHEN** a user types `/team/r` and the matching effective command appears on a later catalog page
- **THEN** the menu includes `/team/review` with its effective source and metadata
- **AND** switching sessions replaces the menu data with the new session's catalog

#### Scenario: Complete a command using the keyboard
- **WHEN** the menu is open and the user moves the active option with the arrow keys and confirms it with Enter or Tab
- **THEN** the composer fills in that command and leaves focus in the input for editing, adding arguments, or explicitly sending
- **AND** pointer selection behaves the same way

#### Scenario: Leave command completion
- **WHEN** the user presses Escape, starts entering arguments, or types a second leading slash
- **THEN** the list closes without changing the draft
- **AND** ordinary text entry, Shift+Enter, and input-method composition retain their existing behavior

#### Scenario: Catalog unavailable
- **WHEN** the server advertises commands but catalog loading fails
- **THEN** the menu shows an accessible loading error and the composer still accepts text and known command lines

### Requirement: Submit slash input with session command semantics
On a command-capable server the composer SHALL submit text using the command-aware API. It SHALL handle ordinary turns, template turns, and system invocation receipts according to their response types. On servers without the capability it SHALL use existing literal turn submission.

#### Scenario: Send a template or system command
- **WHEN** the user sends a template or system command
- **THEN** a template receipt starts normal turn tracking, and a system receipt starts outcome tracking without creating a user message or displaying turn cancellation controls for the action
- **AND** the composer uses ordinary-message backend overrides only for ordinary turns

#### Scenario: Send a literal leading slash
- **WHEN** the user submits `//team/review` on a command-capable server
- **THEN** the ordinary message shows `/team/review` while sending and after persistence
- **AND** bare slash, slash followed by whitespace, and text with a slash elsewhere retain ordinary-message semantics

#### Scenario: Command rejected
- **WHEN** admission rejects an unknown command, invalid arguments, or a conflicting action
- **THEN** the UI shows the returned problem and keeps the draft editable
- **AND** the rejected input appears as no transcript entry

### Requirement: Distinguish commands in the transcript
Command rows SHALL display a source label with the invocation name and layer. System and template commands SHALL use a matching sheet-and-slash icon pair in the existing message icon style. The system sheet SHALL be blank apart from the slash, the template sheet SHALL include text lines, and both SHALL have a kind-specific tooltip and accessible name.

#### Scenario: Commands among ordinary messages
- **WHEN** a user reads a session containing ordinary messages, a system action, and a template command
- **THEN** the transcript shows each system action once at admission, and each template command once in place of its linked user message
- **AND** command rows retain their stored source when the effective catalog changes

### Requirement: Show system command outcomes
The transcript SHALL show admitted system actions with their invocation name and running, done, or failed state. It SHALL recover outcomes from durable history, reconcile live updates by invocation ID, and present the available command-specific result or safe failure detail.

#### Scenario: Compaction progresses or fails
- **WHEN** an admitted compaction changes state
- **THEN** the same row updates from running to done or failed and shows the returned compaction outcome, including a distinct no-op result when supplied

#### Scenario: Read search or help outcomes
- **WHEN** a search or help action completes
- **THEN** the UI displays authorized search hits with their sources and excerpts, or the help command list
- **AND** the UI distinguishes empty search results from unavailable or failed results and renders all returned text literally

#### Scenario: Reload or reconnect
- **WHEN** the user reloads, receives a repeated event, or reconnects after replay expires
- **THEN** paginated durable history restores the invocation and current state in the same transcript position without duplicate rows

### Requirement: Expand a submitted template command
The transcript SHALL show the original template command line by default. An accessible in-place disclosure SHALL show the stored prompt as literal text, bolding inserted arguments and showing `<default>` at recorded argument positions when the template was invoked without arguments.

#### Scenario: Inspect a multiline template after reload
- **WHEN** a user expands a template command submitted with quoted or multiline arguments
- **THEN** the view preserves the stored prompt text and line breaks and bolds only the inserted argument spans
- **AND** the collapsed line retains the submitted spelling, spacing, and quoting

#### Scenario: Inspect a template invoked without arguments
- **WHEN** the user expands a template command submitted without arguments
- **THEN** `<default>` appears at each placeholder or at the append position for a template that takes arguments without placeholders

#### Scenario: Older template history
- **WHEN** a stored template message has provenance but lacks display metadata
- **THEN** the collapsed row shows the recorded slash name and source and the disclosure shows the stored prompt without inferred annotations
