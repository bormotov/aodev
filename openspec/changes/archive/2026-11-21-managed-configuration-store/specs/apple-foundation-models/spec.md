# Apple Foundation Models Delta

## MODIFIED Requirements

### Requirement: Apple backend availability

The `apple-fm` backend SHALL be enabled in code defaults. At startup the application SHALL check platform and SDK eligibility and disable the backend for the current run if a prerequisite is unavailable. The configured backend and its saved options SHALL retain their configured values. Backend checks SHALL report actionable availability information for missing prerequisites or an unavailable model.

#### Scenario: Unavailable model

- **WHEN** the Apple model is unavailable
- **THEN** the backend check reports `unavailable` and the reported reason

#### Scenario: Unsupported platform or missing SDK

- **WHEN** the Apple backend fails its startup platform or SDK check
- **THEN** regular startup continues
- **AND** the backend cannot run in that process and its readiness check reports the reason
- **AND** the disablement is not persisted
