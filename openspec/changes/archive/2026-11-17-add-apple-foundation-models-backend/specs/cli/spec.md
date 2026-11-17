# Spec Delta

## ADDED Requirements

### Requirement: Apple backend readiness details
`aodev backends check ID` SHALL show the Apple backend's availability outcome and the reported reason when unavailable.

#### Scenario: Apple Intelligence unavailable
- **WHEN** the Apple model is unavailable and the user checks its backend
- **THEN** the command reports the availability reason
