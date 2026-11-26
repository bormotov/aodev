# Spec Delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session and resolve its referenced agent's current configuration and effective attached Skills in the session context once at turn start. It SHALL append the user message to history and, when the digest is enabled, compute and render it once before generation. The shared prompt assembly SHALL use the resolved agent system prompt and effective Skill names, descriptions, and origins, then one system message for a nonempty digest, then the session history in order. Skill bodies MUST NOT be included in the initial prompt. The model SHALL be able to load an attached Skill's current body on demand through an implementation-defined mechanism that uses the same effective Skill set as the catalog. A successful digest read SHALL emit the existing recall event with the configured memory implementation's stable author identity of kind `memory`. The digest SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with attached Skills and eligible entries that fit the enabled digest
- **THEN** the harness reads contextual memory once, independently of the new user message's text
- **AND** the prompt begins with the agent system prompt and Skill names, descriptions, and origins, followed by one system message containing the escaped digest with scope and available source information
- **AND** the prompt then contains the session history ending with the new user message
- **AND** Skill bodies are available on demand

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session
- **THEN** its prompt contains the user and assistant messages from the first turn before the new user message
- **AND** its digest reflects eligible memory as of the second turn's read

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the enabled digest read succeeds
- **THEN** the recall event identifies the memory implementation with kind `memory` and the same opaque ID across turns and restarts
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
- **THEN** the turn omits the agent instruction message and still includes any attached Skill summaries, a nonempty digest if available, and session history in order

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

### Requirement: Turn recall uses one shared default memory scope

Automatic turn recall SHALL use relevant scope for every session. Its context SHALL use the stored session project ID and that project's owning workspace, or the active configured workspace for projectless sessions, along with the resolved turn agent ID and the persisted user message author ID. Missing IDs SHALL remain absent. Project membership SHALL survive missing or unavailable project directories.

#### Scenario: Default recall for a project session

- **WHEN** the enabled digest is built for a project session
- **THEN** the read uses the stored project ID, its owning workspace ID, and the resolved agent and user IDs in relevant mode

#### Scenario: The configured default is all-memory

- **WHEN** an explicit memory search uses all-memory mode during a turn
- **THEN** the search can consider all memory under the explicit search rules
- **AND** the automatic digest uses relevant scope

#### Scenario: Projectless turn with project scope configured

- **WHEN** the enabled digest is built for a projectless session in a configured workspace
- **THEN** the read uses the active workspace, agent, and user IDs and no project ID

#### Scenario: A project's directory is unavailable

- **WHEN** the enabled digest is built for a session whose project still exists but has no usable directory
- **THEN** the read still uses the stored project ID and owning workspace ID

#### Scenario: The user differs from the implicit local human

- **WHEN** a server turn persists a user message for the current viewer and builds the enabled digest
- **THEN** the read uses that message's actual author ID for the user binding
