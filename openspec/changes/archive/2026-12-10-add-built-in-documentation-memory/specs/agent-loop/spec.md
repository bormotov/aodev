# Spec Delta

## ADDED Requirements

### Requirement: The turn prompt advertises built-in documentation

When the packaged documentation source is available, the harness SHALL append a compact documentation catalog to the trusted system prompt after Skill summaries and before the digest. The catalog SHALL list each available audience and its chunk count and SHALL NOT include chunk text. It SHALL remain stable for the turn. When the source is unavailable, no catalog section is added.

#### Scenario: Documentation is available

- **WHEN** a turn starts with a loaded documentation artifact
- **THEN** the trusted system prompt includes each available audience and its chunk count
- **AND** the catalog appears after the Skill summaries and before the digest message

#### Scenario: Documentation is unavailable

- **WHEN** a turn starts without a loaded documentation artifact
- **THEN** the prompt contains no documentation catalog section
- **AND** the rest of the prompt composition is unchanged

#### Scenario: The catalog contains no chunk text

- **WHEN** the prompt includes the documentation catalog
- **THEN** the catalog contains metadata and counts only
- **AND** no documentation chunk body appears in the trusted system prompt

#### Scenario: The catalog is stable across model requests

- **WHEN** one turn makes multiple model requests after tool calls
- **THEN** each request uses the same documentation catalog
- **AND** the turn does not rebuild it from disk

### Requirement: The automatic digest excludes built-in documentation

The automatic digest SHALL read only stored memory. Built-in documentation SHALL NOT appear as recalled entries or consume the digest budget. Documentation SHALL remain available through explicit memory search and read. The recall event SHALL describe only stored memory.

#### Scenario: Documentation does not enter the digest

- **WHEN** a turn starts with both stored memory entries and a loaded documentation artifact
- **THEN** the digest system message contains only eligible stored entries

#### Scenario: The digest budget is unaffected

- **WHEN** the digest budget is computed with documentation available
- **THEN** documentation chunks do not reduce the space available to stored entries
- **AND** an empty stored result produces no digest message

#### Scenario: Explicit documentation search still works

- **WHEN** the agent calls `memory_search` with an audience during the turn
- **THEN** documentation is returned from the read-only source
- **AND** the digest and recall event remain unchanged
