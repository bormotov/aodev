# Spec Delta

## ADDED Requirements

### Requirement: The harness offers memory saving at session lifecycle boundaries

The regular server SHALL offer a save pass when a successful turn returns a session to idle. The regular CLI SHALL offer it when a successful single-turn invocation ends or chat ends normally after successful activity. A harness that compacts or truncates live conversation context SHALL offer the pass before that reduction removes new activity.

#### Scenario: A server turn finishes successfully

- **WHEN** an enabled session completes a successful server turn with new committed activity
- **THEN** the turn completes normally and the harness offers that activity to the save pass

#### Scenario: Normal CLI exit

- **WHEN** an enabled persistent `run` completes successfully or an enabled persistent `chat` reaches EOF or a blank line after a successful turn
- **THEN** the harness offers a save pass before the command exits

#### Scenario: Context reduction

- **GIVEN** a harness with a live context reduction path and eligible new activity about to be removed from context
- **WHEN** the harness reaches that path
- **THEN** it offers the save pass the affected activity before reducing the context
- **AND** the reduction proceeds when the bounded pass finishes, fails, or times out

### Requirement: Memory saving inherits its system setting by default

The harness SHALL resolve the per-agent override against the system startup default `memory.save_on_events`. The default SHALL be false when unconfigured. The setting SHALL follow the existing startup configuration precedence and managed configuration rules.

#### Scenario: An agent inherits or overrides the default

- **WHEN** two agents have null and false overrides and the system default is true
- **THEN** the first is eligible for a pass and the second is disabled
- **WHEN** an agent explicitly enables saving with a false system default
- **THEN** that agent is eligible for a pass

#### Scenario: An operator stages a new system default

- **WHEN** an operator stages `memory.save_on_events` through managed configuration on a supporting server
- **THEN** the pending value is visible and the running default changes only after restart under normal precedence

### Requirement: A memory save pass uses the agent's authorized memory tools

The pass SHALL ask the agent to save durable decisions, agreements, facts, and unfinished work worth resuming. It SHALL use only selected memory tools available to the runtime and require at least one tool capable of saving content. All memory reads and writes SHALL follow the existing scope, provenance, validation, escaping, and exact-duplicate rules.

#### Scenario: Only selected memory tools can run

- **WHEN** the pass runs for an agent with memory search and add selected and other tools available in its ordinary turn
- **THEN** only memory search and add are callable in the pass
- **AND** an add derives scope and provenance from the originating session and user

#### Scenario: No eligible memory write is available

- **WHEN** the selected tools can only read or delete, or the backend or runtime cannot provide durable memory tools
- **THEN** the harness skips the pass without calling the model

#### Scenario: The agent finds nothing worth keeping

- **WHEN** the agent completes the pass without invoking a memory mutation
- **THEN** the harness saves no generated notes or summary

### Requirement: A memory save pass consumes only new activity

The harness SHALL track the newest committed ordinary activity offered per session and skip a boundary with no newer activity. A pass SHALL leave the session transcript and live model conversation untouched. Its own output and memory writes SHALL never count as activity or raise another save event.

#### Scenario: A boundary is repeated or a session is reopened

- **WHEN** another boundary offers the same committed activity, including after reopen
- **THEN** a second pass does not run for that activity

#### Scenario: New activity follows a failed attempt

- **WHEN** a pass fails or times out and the session later reaches another eligible boundary with newer activity
- **THEN** the newer activity is eligible for a pass

### Requirement: Memory saving has a bounded lifetime and a session log

The pass SHALL have independent time and work limits. Failure or timeout SHALL preserve the ordinary result and any already committed memory changes. The harness SHALL log the trigger, pass start, and terminal outcome or skip reason with the session ID. Logs SHALL report safe tool outcomes or counts and follow the existing content logging rules.

#### Scenario: A save times out after a write

- **WHEN** the save pass commits a memory entry and then times out
- **THEN** the session log records the timeout and committed write outcome
- **AND** the entry remains available and the ordinary turn or command retains its result

#### Scenario: A server save is still running

- **WHEN** a server pass is running for a completed turn
- **THEN** clients can observe the terminal turn result and start a subsequent turn
- **AND** the save prompt, generated text, and tool results do not appear in the ordinary turn stream
