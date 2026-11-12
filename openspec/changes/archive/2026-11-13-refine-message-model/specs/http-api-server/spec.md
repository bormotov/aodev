# Spec Delta

## ADDED Requirements

### Requirement: The server maps typed messages and reasoning
The server SHALL map typed parts and generation metadata between the domain and generated API DTOs, emit the part type for each delta, and reject non-text user input with `400 validation_error`.

#### Scenario: Typed response and request validation
- **WHEN** a reasoning turn completes and a user submits a reasoning part
- **THEN** the response and events use the contract's typed shapes and the invalid input is rejected
