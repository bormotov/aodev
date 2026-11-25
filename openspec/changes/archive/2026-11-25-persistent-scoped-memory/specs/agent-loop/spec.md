# Spec Delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session and resolve its referenced agent's current configuration and effective attached Skills in the session context once at turn start. It SHALL append the user message to history, recall memory exactly once with the user input as the query and a default limit of three records, passing the resolved turn context and effective memory mode, and build the backend prompt from the resolved agent system prompt, effective attached Skills' names, descriptions, and origins, one system message when memory records are returned, and session history in order. The effective agent system prompt and Skill summaries SHALL be assembled in one place from that turn's resolved configuration. Skill bodies MUST NOT be included in the initial prompt; the model SHALL be able to load an attached Skill's current body on demand through an implementation-defined mechanism that uses the same effective Skill set as the catalog. The successful recall event SHALL carry the configured memory implementation's stable author identity of kind `memory`. Recalled records SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with a user input, attached Skills, and recall returns records
- **THEN** memory is queried exactly once with that input and a limit of three
- **AND** the prompt begins with the agent system prompt and Skill names, descriptions, and origins, followed by one system message containing the recalled records
- **AND** the prompt then contains the session history ending with the new user message
- **AND** Skill bodies are available on demand and are not included in the initial prompt

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session
- **THEN** its prompt contains the user and assistant messages from the first turn before the new user message

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the configured memory implementation returns records or an empty result
- **THEN** the recall event identifies that implementation with kind `memory` and the same opaque ID across turns and restarts
- **AND** the recall creates no transcript message or participant

#### Scenario: Agent instructions are empty

- **WHEN** the resolved system prompt is empty
- **THEN** the turn omits the agent instruction message and still includes any attached Skill summaries, recalled records, and session history in order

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

Turn recall SHALL use a single runtime default mode, initially relevant, for every session. Its context SHALL use the stored session project ID and that project's owning workspace, or the active configured workspace for projectless sessions, along with the resolved turn agent ID and the persisted user message author ID. Missing IDs SHALL remain absent. Project membership SHALL survive missing or unavailable project directories.

#### Scenario: Default recall for a project session

- **WHEN** a turn starts in a project session with the initial default
- **THEN** it queries memory once with the session's stored project ID, its owning workspace ID, the turn agent and user IDs, and relevant mode

#### Scenario: The configured default is all-memory

- **WHEN** the shared default is set to all-memory and a turn starts
- **THEN** it queries memory once in all-memory mode with the available context IDs for ranking

#### Scenario: Projectless turn with project scope configured

- **WHEN** a projectless session starts a turn with a configured workspace and relevant mode
- **THEN** it queries memory once in relevant mode with the active workspace, agent, and user IDs and no project ID

#### Scenario: A project's directory is unavailable

- **WHEN** a turn starts for a session whose project still exists but has no usable directory
- **THEN** memory still receives the stored project ID and owning workspace ID

#### Scenario: The user differs from the implicit local human

- **WHEN** a server turn persists a user message for the current viewer
- **THEN** memory uses that message's actual author ID for the user binding
