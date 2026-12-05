# Spec Delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session and resolve its referenced agent's current configuration and effective attached Skills in the session context once at turn start. It SHALL append the user message to history and, when the digest is enabled, compute and render it once before generation. The shared prompt assembly SHALL use the resolved agent system prompt and effective Skill names, descriptions, and origins, then one system message for a nonempty digest, then the active conversation context in order. When the session has a committed compaction, that context comprises the compact summary as untrusted historical data followed by the messages after its boundary. With no compaction, it comprises the full session history. Skill bodies MUST NOT be included in the initial prompt. The model SHALL be able to load an attached Skill's current body on demand through an implementation-defined mechanism that uses the same effective Skill set as the catalog. A successful digest read SHALL emit the existing recall event with the configured memory implementation's stable author identity of kind `memory`. The digest SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with attached Skills and eligible entries that fit the enabled digest
- **THEN** the harness reads contextual memory once, independently of the new user message's text
- **AND** the prompt begins with the agent system prompt and Skill names, descriptions, and origins, followed by one system message containing the escaped digest with scope and available source information
- **AND** the prompt then contains the active conversation context ending with the new user message
- **AND** Skill bodies are available on demand

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session without a committed compaction
- **THEN** its prompt contains the user and assistant messages from the first turn before the new user message
- **AND** its digest reflects eligible memory as of the second turn's read

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the enabled digest read succeeds
- **THEN** the recall event identifies that implementation with kind `memory` and the same opaque ID across turns and restarts
- **AND** an empty digest adds no prompt section
- **AND** the recall creates no transcript message or participant

#### Scenario: Memory changes during a turn

- **WHEN** memory changes after the digest is prepared and a tool call leads to a subsequent model request
- **THEN** the subsequent request uses the same digest without reading memory again
- **AND** reconnecting to the event stream for the same turn does not rebuild the digest

#### Scenario: Digest is disabled

- **WHEN** the effective digest budget is zero
- **THEN** the harness skips the automatic memory read, emits no successful recall event, and adds no digest section
- **AND** configured and available explicit memory tools can still run

#### Scenario: Agent instructions are empty

- **WHEN** the resolved system prompt is empty
- **THEN** the turn omits the agent instruction message and still includes any attached Skill summaries, a nonempty digest if available, and the active conversation context in order

#### Scenario: No Skills are attached

- **WHEN** the resolved agent configuration contains no Skills
- **THEN** the prompt contains no Skill summary and otherwise retains existing prompt composition

#### Scenario: The model loads a Skill body

- **WHEN** the model requests an attached Skill's instructions through the implementation-defined loading mechanism
- **THEN** it receives the winning definition's body resolved for this turn and no other Skill bodies are added to the initial prompt

#### Scenario: Agent changes during a running turn

- **WHEN** an agent, attached Skill record, or disk Skill file changes after the turn resolves its configuration
- **THEN** the turn continues using its already resolved settings and Skill values
- **AND** a subsequent turn resolves the changed values

#### Scenario: A request names an unavailable Skill

- **WHEN** the model requests a Skill outside this turn's effective attached set
- **THEN** the loading mechanism returns a tool error and exposes no Skill body

#### Scenario: Resume after compaction

- **WHEN** a turn starts in a reopened session with a committed compaction
- **THEN** its prompt contains the compact summary and retained exchanges before the new user message
- **AND** the original covered messages remain in the transcript and system-action events stay out of the prompt
