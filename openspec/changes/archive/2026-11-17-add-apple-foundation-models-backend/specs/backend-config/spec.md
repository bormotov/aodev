# Spec Delta

## ADDED Requirements

### Requirement: Apple backend configuration
The backend registry SHALL accept `apple-fm` with optional supported model options and a positive `max_sessions`, defaulting to 16. The SDK SHALL be a platform-marked optional extra and imported lazily.

#### Scenario: Missing optional dependency
- **WHEN** an Apple backend is selected without its SDK installed
- **THEN** startup or the backend check reports the missing extra and installation guidance
