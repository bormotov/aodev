# Agent System Information API

## ADDED Requirements

### Requirement: The Agent API advertises and configures system information tools

Implementations supporting the suite SHALL advertise `agent-system-information` in Info. Existing authenticated Agent create and update operations SHALL accept optional boolean `system_information_enabled`. Agent responses SHALL include its effective value when support is advertised. The suite SHALL use existing turn operations.

#### Scenario: An older client creates an Agent
- **WHEN** a client creates an Agent against a supporting server and omits the new field
- **THEN** the server returns the Agent with `system_information_enabled` set to false

#### Scenario: A client reads and edits the setting
- **WHEN** a client detects support in Info and enables the setting through Agent management
- **THEN** subsequent Agent reads return true and normal update omission preserves it

#### Scenario: A client supplies an invalid setting
- **WHEN** an Agent create or update includes null or a non-boolean value in the opt-in field
- **THEN** the request fails validation without saving any part of the change
