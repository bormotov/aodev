# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers typed messages and reasoning
The black-box suite SHALL validate typed message shapes, assistant backend metadata, reasoning deltas and persisted parts, and rejection of reasoning user input, while retaining existing coverage.

#### Scenario: Reasoning and validation
- **WHEN** the suite invokes `/think` and submits a reasoning input part
- **THEN** it verifies the reasoning stream and stored part and the `400 validation_error`
