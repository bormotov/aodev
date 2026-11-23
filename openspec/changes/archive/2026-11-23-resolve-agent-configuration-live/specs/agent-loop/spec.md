# Spec Delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session and resolve its referenced agent's current configuration and attached Skills once at turn start. It SHALL append the user message to history, recall memory exactly once with the user input as the query and a default limit of three records, and build the backend prompt from the resolved agent system prompt, attached Skills' names and descriptions, one system message when memory records are returned, and session history in order. The effective agent system prompt and Skill summaries SHALL be assembled in one place from that turn's resolved configuration. Skill bodies MUST NOT be included in the initial prompt; the model SHALL be able to load an attached Skill's current body on demand through an implementation-defined mechanism. The successful recall event SHALL carry the configured memory implementation's stable author identity of kind `memory`. Recalled records SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with a user input, attached Skills, and recall returns records
- **THEN** memory is queried exactly once with that input and a limit of three
- **AND** the prompt begins with the agent system prompt and Skill names and descriptions, followed by one system message containing the recalled records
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
- **THEN** it receives the body resolved for this turn and no other Skill bodies are added to the initial prompt

#### Scenario: Agent changes during a running turn

- **WHEN** an agent or attached Skill changes after the turn resolves its configuration
- **THEN** the turn continues using its already resolved settings and Skill values
- **AND** a subsequent turn resolves the changed values

### Requirement: Generation honors the captured backend and model binding

A turn SHALL use the backend and model binding in the configuration resolved at turn start by default. An override selecting a different backend SHALL use that backend's model selection and leave the agent identity intact. A concrete model that the selected backend cannot serve SHALL fail through the existing backend error path.

#### Scenario: Agent is edited between turns

- **WHEN** the agent's backend, model, or system prompt changes after a session is created and before a turn starts
- **THEN** the turn uses the current backend, model binding, and instructions

#### Scenario: A different backend is selected for one turn

- **WHEN** a turn specifies a different backend
- **THEN** the turn uses that backend's model selection while retaining the resolved instructions and agent identity

### Requirement: Tool calls are executed until a text reply is produced

In client tool mode, when a completion contains tool calls, the loop SHALL execute each call, append the assistant message and the resulting tool messages, and request another completion. A client-mode turn MUST make at most the resolved agent's `max_steps` backend calls, defaulting to 100, and each backend call and tool execution MUST appear in the event stream.

#### Scenario: Tool step

- **WHEN** the backend returns a completion containing a tool call
- **THEN** the stream reports the tool call and its result
- **AND** the loop requests another completion whose prompt includes the assistant and tool messages

#### Scenario: Default maximum steps

- **WHEN** an agent has no explicitly configured maximum step count
- **THEN** its turn permits up to 100 backend calls
