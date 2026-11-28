# Spec Delta

## ADDED Requirements

### Requirement: Backends tab offers OpenRouter setup before configuration

System → Backends SHALL show OpenRouter as available for setup when the connected server supports the kind and the configuration has no OpenRouter entry. With managed editing available, the operator SHALL be able to stage an ID, a credential source, and an optional default model in one revision-checked write.

#### Scenario: First startup with an older configuration

- **WHEN** a server that supports OpenRouter starts with a legacy or absent managed file and no OpenRouter entry in any active layer
- **THEN** System → Backends shows an OpenRouter setup option
- **AND** the unconfigured provider is absent from the running backend list and agent backend selector

#### Scenario: Stage OpenRouter through System

- **WHEN** an operator provides an unused backend ID and a valid direct API key or environment reference
- **THEN** System stages the new backend and settings with the current managed revision
- **AND** reopening the tab before restart shows its pending configuration and restart status with the direct key masked
- **AND** after restart the backend appears in the running backend list and its options use the existing backend configuration group

#### Scenario: An existing backend uses the suggested ID

- **WHEN** another backend already uses the proposed ID in the running or pending configuration
- **THEN** System requires a different ID and preserves the existing entry

#### Scenario: Managed editing is unavailable

- **WHEN** the server supports OpenRouter but configuration is read-only
- **THEN** System shows that OpenRouter is available for setup and explains the file-based configuration path

#### Scenario: The connected server does not support OpenRouter

- **WHEN** the WebUI connects to an older server that does not advertise OpenRouter support
- **THEN** System omits the OpenRouter setup option
