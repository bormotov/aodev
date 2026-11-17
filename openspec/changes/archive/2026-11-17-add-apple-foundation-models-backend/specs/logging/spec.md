# Spec Delta

## ADDED Requirements

### Requirement: Native backend diagnostics omit content
Apple backend errors SHALL be logged once at WARNING with SDK error class and status when available; message content SHALL be DEBUG-only. Session reuse or rebuild and its reason SHALL be logged at INFO without content.

#### Scenario: SDK failure
- **WHEN** an SDK error occurs
- **THEN** the warning identifies its class and available status without prompt, response or tool content
