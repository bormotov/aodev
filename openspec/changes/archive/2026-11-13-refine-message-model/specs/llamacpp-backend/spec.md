# Spec Delta

## ADDED Requirements

### Requirement: llama.cpp reports model identity
The backend SHALL report the model file name in completion metadata and SHALL treat inline reasoning markers as ordinary text in this change.

#### Scenario: Completion model
- **WHEN** llama.cpp completes a model call
- **THEN** the completion identifies the model file name
