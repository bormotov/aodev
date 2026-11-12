# Spec Delta

## ADDED Requirements

### Requirement: Stub can emit reasoning
The stub SHALL emit the text after `/think ` as reasoning before its normal reply.

#### Scenario: Reasoning trigger
- **WHEN** the user input starts with `/think example`
- **THEN** a reasoning delta contains `example` before the reply text
