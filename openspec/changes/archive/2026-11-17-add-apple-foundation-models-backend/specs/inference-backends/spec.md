# Spec Delta

## ADDED Requirements

### Requirement: Existing backends declare capabilities
Stub and Ollama SHALL declare client tool mode; llama.cpp SHALL declare client mode only when configured to support tools and otherwise none. Each backend SHALL accurately declare statefulness and usage reporting.

#### Scenario: Tool-disabled llama.cpp
- **WHEN** llama.cpp is configured without tool support
- **THEN** it declares tool mode `none`

#### Scenario: Ollama model rejects tools
- **WHEN** an Ollama model does not support advertised tools
- **THEN** its existing request-time rejection is preserved
