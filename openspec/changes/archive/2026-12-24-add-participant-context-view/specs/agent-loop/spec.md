# Spec Delta

## ADDED Requirements

### Requirement: One history view for model requests and accounting
Every model request built from session history SHALL use the acting agent's participant view as its sole source of conversation context. Any history-based token accounting SHALL use that same view. Provider-reported usage SHALL remain authoritative. Existing one-user, one-agent chats SHALL retain identical model input and prompt cache behavior for identical runtime inputs.

#### Scenario: A tool completes during a turn
- **WHEN** generation continues after a tool result or a resumed turn
- **THEN** the request includes the updated participant view with the agent's completed exchange exactly once
- **AND** the existing system and digest ordering is preserved

#### Scenario: Account for the visible request
- **WHEN** context size is calculated for a log with multiple incoming authors and private tool activity from another agent
- **THEN** the calculation includes rendered labels and excludes hidden activity
- **AND** any token usage returned by the provider passes through unchanged

#### Scenario: Preserve the cached prefix
- **WHEN** a one-user, one-agent chat with a digest, compacted history and linked tool results continues with identical settings and inputs
- **THEN** serialized prompt roles, text, call data, cache controls and conversation affinity match the previous request construction
- **AND** no membership metadata or new labels enter the prompt
