# Spec Delta

## ADDED Requirements

### Requirement: Routing errors remain available without credentials
The black-box suite SHALL check JSON routing errors without credentials, including an unknown path and a disallowed method, regardless of whether a bearer token is configured.

#### Scenario: Protected deployment routing errors
- **WHEN** the suite requests an unknown path or disallowed method without credentials
- **THEN** it observes the corresponding 404 or 405 problem response
