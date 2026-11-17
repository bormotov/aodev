# Spec Delta

## MODIFIED Requirements

### Requirement: WebUI presents typed reasoning and generation
The UI SHALL render the refined role and part union, keep reasoning in a collapsed thinking block by default, and show available backend, model, finish reason and token usage on assistant messages. Streamed deltas SHALL be rendered according to their part type.

#### Scenario: Reasoning and metadata
- **WHEN** a stored assistant reply includes reasoning and generation metadata
- **THEN** reasoning is collapsed by default
- **AND** the available backend, model, finish reason and token usage are displayed
