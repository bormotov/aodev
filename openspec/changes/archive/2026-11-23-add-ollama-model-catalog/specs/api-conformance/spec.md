# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers backend model catalogs

The conformance suite SHALL gate model catalog checks on `backend-model-catalog` and exercise the HTTP contract using a deterministic backend fixture. The fixture SHALL provide multiple identifiers and support a controlled catalog change without requiring installed models.

#### Scenario: Read a catalog after a provider change

- **WHEN** the suite reads a participating backend's catalog, changes the fixture's catalog and reads it again
- **THEN** each response validates against OpenAPI and the second response reflects the change

#### Scenario: Bind a model from a catalog

- **WHEN** the suite creates an Agent with a listed identifier and creates a session referencing that Agent
- **THEN** the Agent and session snapshot both report the selected identifier
- **AND** an Agent write with a nondefault identifier missing from the catalog is rejected

#### Scenario: Check access and unsupported IDs

- **WHEN** the suite invokes discovery without valid credentials on an authenticated server, or invokes it with valid credentials for an unknown or unsupported backend
- **THEN** the response validates against the corresponding OpenAPI problem shape and code
