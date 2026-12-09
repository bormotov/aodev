# API conformance

## ADDED Requirements

### Requirement: Conformance covers OpenSpec project support

The HTTP-only suite SHALL gate OpenSpec checks on `openspec` and use documented fixtures for a project directory with an OpenSpec root and for the reported CLI version. It SHALL validate state, change, artifact and archive reads, the disabled project and unknown change responses, enabling outcomes for a supported, an unsupported and a missing CLI, and `openspec.updated` after enabling and disabling, against the contract.

#### Scenario: Reads and refusals

- **WHEN** the suite reads a fixture project's OpenSpec state, a change, an artifact and the archive, and requests an unknown change and a disabled project
- **THEN** it verifies the documented shapes and the `openspec_change_not_found` and `openspec_unavailable` problems

#### Scenario: Enabling outcomes

- **WHEN** the suite enables OpenSpec support with a supported reported version, an unsupported one and no CLI
- **THEN** it verifies the enabled project, `openspec_version_unsupported` with the reported version and range, and `openspec_cli_unavailable`

#### Scenario: Change events over HTTP

- **WHEN** the suite opens a session stream for a session in the fixture project and enables and disables OpenSpec support through HTTP
- **THEN** it reads one `openspec.updated` event per change in event order
