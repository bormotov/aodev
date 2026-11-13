# Spec Delta

## ADDED Requirements

### Requirement: Invalid Host problem code
The contract SHALL document `invalid_host` as a 400 problem code for deployments that validate the Host header.

#### Scenario: Host is rejected
- **WHEN** an implementation rejects an invalid Host
- **THEN** its problem document uses code `invalid_host`
