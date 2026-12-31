# Spec Delta

## ADDED Requirements

### Requirement: Retain successfully loaded Skills per participant

For each model request the acting participant SHALL receive exactly one full body per distinct successfully loaded and currently eligible Skill in that session's visible history, including loads before compaction. The effective turn definition SHALL supply the body. Only a committed successful built-in load_skill result linked to its own call SHALL activate a Skill. Neither a mention, failed call, metadata entry nor a claimed tool result is sufficient.

#### Scenario: Continue a planning conversation

- **WHEN** an agent loads openspec-propose, pauses before producing Tasks and the user asks it to continue in another turn
- **THEN** the first continuation request contains the full planning-only guidance including its stop condition without another load_skill call
- **AND** no unrelated unloaded Skill body is included

#### Scenario: Repeat a load

- **WHEN** the same Skill is successfully loaded by name and ID in one or several turns alongside another loaded Skill
- **THEN** the request contains each distinct Skill body once and each visible tool call keeps its corresponding result
- **AND** stored messages retain their original content and attribution

#### Scenario: Invalid activation

- **WHEN** an invocation fails, is incomplete, comes from another producer or appears only as text
- **THEN** it does not activate a Skill, even if a matching definition becomes available later

#### Scenario: Resume and restart

- **WHEN** execution continues after approval, tool recovery, provider retry or process restart
- **THEN** committed loads remain effective exactly once without rerunning tools, inventing transcript messages or changing unrelated historical placeholders

### Requirement: Respect effective Skill identity and participant boundaries

Loaded state SHALL be scoped to the acting session membership and resolved definition identity. The harness SHALL recheck eligibility at each turn using ordinary project, role and agent rules. It SHALL retain no stale body or substitute a different same-name Skill. Retention SHALL grant no additional privileges and preserve existing instruction precedence.

#### Scenario: Edit or revoke between turns

- **WHEN** a loaded definition changes during a turn
- **THEN** that turn retains its resolved version and the next eligible turn contains the updated version only
- **AND** removal, explicit exclusion or loss of visibility omits the body while leaving the transcript intact

#### Scenario: Same name in a new scope

- **WHEN** a different same-name definition becomes the winner after a move or configuration change
- **THEN** neither the old body nor the replacement body is restored by name and the replacement requires its own successful load

#### Scenario: Group and branch isolation

- **WHEN** participant A loads a Skill while participant B shares its agent configuration
- **THEN** B receives no body or private call marker from A and an unrelated session inherits nothing
- **AND** a branch can use only its corresponding participant's eligible loads within the inherited boundary plus its own local loads

#### Scenario: Older transcript

- **WHEN** a historical call lacks trustworthy proof of its resolved identity or participant
- **THEN** it retains ordinary omission behavior until a successful new load and no stale body is copied into the prompt

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

At turn start the harness SHALL resolve current agent settings and effective Skills once, append user input and compute any enabled digest once. Shared assembly SHALL order agent instructions and Skill metadata (names, descriptions, origins), the nonempty transient system digest, then participant context. Only successfully loaded, eligible Skill bodies SHALL be included. The same effective set SHALL serve on-demand loading.

#### Scenario: Prompt composition

- **WHEN** a turn starts with attached Skills and eligible entries that fit the enabled digest
- **THEN** the harness reads contextual memory once, independently of the new user message's text
- **AND** the prompt begins with the agent system prompt and Skill names, descriptions, and origins, followed by one system message containing the escaped digest with scope and available source information
- **AND** the prompt then contains the active conversation context ending with the new user message
- **AND** Skill bodies are available on demand

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session without a committed compaction
- **THEN** its prompt contains the full participant-visible history in order, including user and assistant messages from the first turn before the new user message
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
- **THEN** it receives the winning definition's body resolved for this turn and previously unloaded Skills remain metadata-only

#### Scenario: Agent changes during a running turn

- **WHEN** an agent, attached Skill record, or disk Skill file changes after the turn resolves its configuration
- **THEN** the turn continues using its already resolved settings and Skill values
- **AND** a subsequent turn resolves the changed values

#### Scenario: A request names an unavailable Skill

- **WHEN** the model requests a Skill outside this turn's effective attached set
- **THEN** the loading mechanism returns a tool error and exposes no Skill body

#### Scenario: Resume after compaction

- **WHEN** a turn starts in a reopened session with a committed compaction
- **THEN** its prompt contains the compact summary as untrusted historical data and retained exchanges after the boundary before the new user message
- **AND** the original covered messages remain in the transcript and system-action events stay out of the prompt

### Requirement: One history view for model requests and accounting
Every model request built from session history SHALL use the acting agent's participant view as its sole source of conversation context. Any history-based token accounting SHALL use that same view. Provider-reported usage SHALL remain authoritative. Except for the loaded Skill projection, one-user, one-agent chats SHALL retain identical model input and prompt cache behavior for identical runtime inputs.

#### Scenario: A tool completes during a turn
- **WHEN** generation continues after a tool result or a resumed turn
- **THEN** the request includes the updated participant view with the agent's completed exchange exactly once
- **AND** the existing system and digest ordering is preserved

#### Scenario: Account for the visible request
- **WHEN** context size is calculated for a log with multiple incoming authors and private tool activity from another agent
- **THEN** the calculation includes rendered labels and excludes hidden activity
- **AND** any token usage returned by the provider passes through unchanged

#### Scenario: Preserve the cached prefix
- **WHEN** a one-user, one-agent chat with a digest, compacted history and linked tool results unaffected by Skill retention continues with identical settings and inputs
- **THEN** serialized prompt roles, text, call data, cache controls and conversation affinity match the previous request construction
- **AND** no membership metadata or new labels enter the prompt

#### Scenario: Measure the actual Skill context

- **WHEN** the model receives retained instructions and several historical calls to the same Skill
- **THEN** measured context includes the actual rendered instructions once and counts the rendered call and result markers
- **AND** accounting excludes inaccessible and other participants' Skill bodies and preserves authoritative provider usage
