# Spec Delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session, append the user message to its history, recall memory exactly once
with the user input as the query and a default limit of three records, and build the backend prompt
from the effective agent system prompt, the attached skills' names and descriptions, one system
message when memory records are returned, and session history in order. The effective agent system
prompt and skill summaries SHALL be assembled in one place from the session's captured agent
configuration. Skill bodies MUST NOT be included in the initial prompt; the model SHALL be able to
load an attached skill's body on demand through an implementation-defined mechanism. The
successful recall event SHALL carry the configured memory implementation's stable author identity
of kind `memory`. Recalled records SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with a user input, attached skills, and recall returns records
- **THEN** memory is queried exactly once with that input and a limit of three
- **AND** the prompt begins with the agent system prompt and skill names and descriptions, followed by one system message containing the recalled records
- **AND** the prompt then contains the session history ending with the new user message
- **AND** skill bodies are available on demand and are not included in the initial prompt

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session
- **THEN** its prompt contains the user and assistant messages from the first turn before the new
  user message

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the configured memory implementation returns records or an empty result
- **THEN** the recall event identifies that implementation with kind `memory` and the same opaque id
  across turns and restarts
- **AND** the recall creates no transcript message or participant

#### Scenario: Agent instructions are empty

- **WHEN** the captured system prompt is empty
- **THEN** the turn omits the agent instruction message and still includes any attached skill
  summaries, recalled records, and session history in order

#### Scenario: No skills are attached

- **WHEN** the captured agent configuration contains no skills
- **THEN** the prompt contains no skill summary and otherwise retains existing prompt composition

#### Scenario: The model loads a skill body

- **WHEN** the model requests an attached skill's instructions through the implementation-defined
  loading mechanism
- **THEN** it receives the body captured with the session and no other skill bodies are added to
  the initial prompt
