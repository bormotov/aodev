# Spec Delta

## MODIFIED Requirements

### Requirement: Apple backend availability

The `apple-fm` backend SHALL be enabled in code defaults. At startup the application SHALL check platform and SDK eligibility for configured-enabled Apple backends and disable them for the current run if a prerequisite is unavailable. The configured backend and its saved options SHALL retain their configured values. Backend checks SHALL report actionable availability information for missing prerequisites or an unavailable model.

#### Scenario: Unavailable model

- **WHEN** the Apple model is unavailable for a configured-enabled backend
- **THEN** the backend check reports `unavailable` and the reported reason

#### Scenario: Unsupported platform or missing SDK

- **WHEN** a configured-enabled Apple backend fails its startup platform or SDK check
- **THEN** regular startup continues
- **AND** the backend cannot run in that process and its readiness check reports the reason
- **AND** the disablement is not persisted

#### Scenario: Apple backend is disabled in configuration

- **WHEN** startup resolves `enabled = false` for an Apple backend
- **THEN** startup skips its platform and SDK checks and readiness reports the configuration reason
- **AND** a subsequent startup with `enabled = true` performs the prerequisite checks
