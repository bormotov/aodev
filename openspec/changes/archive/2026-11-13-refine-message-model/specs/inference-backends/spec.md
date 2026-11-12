# Spec Delta

## ADDED Requirements

### Requirement: Ollama reasoning and model identity
The Ollama backend SHALL map separate thinking output to reasoning deltas, expose a `think` backend setting, and report the actual model name when available. It SHALL map only text content into model prompts.

#### Scenario: Ollama returns thinking
- **WHEN** Ollama returns a separate thinking field
- **THEN** the stream includes reasoning deltas and identifies the model when supplied
