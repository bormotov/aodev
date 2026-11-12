# Spec Delta

## ADDED Requirements

### Requirement: Session inspection controls reasoning visibility
`sessions show` SHALL hide reasoning by default and reveal it with `--reasoning`. With `--full`, assistant messages SHALL display available generation metadata. JSON output SHALL represent typed parts and generation metadata.

#### Scenario: Explicit reasoning display
- **WHEN** a stored assistant message contains reasoning and the user selects `--reasoning`
- **THEN** reasoning is shown; without the flag it is hidden

### Requirement: Session exports preserve message parts
JSON export SHALL include typed parts and generation metadata; Markdown export SHALL include reasoning in a quoted block.

#### Scenario: Export reasoning
- **WHEN** a session with reasoning is exported to Markdown
- **THEN** reasoning appears in a quoted block
