# Spec Delta

## ADDED Requirements

### Requirement: API information can report the server release
The `getInfo` response SHALL keep `version` as the API contract version and MAY include `server_version` as the release version of the running server implementation. Existing clients SHALL remain compatible when `server_version` is present or absent.

#### Scenario: Implementation reports its release
- **WHEN** a client requests `getInfo` from an implementation that knows its release version
- **THEN** the response includes that release in `server_version`
- **AND** `version` continues to identify the API contract version

#### Scenario: Implementation release is unknown
- **WHEN** an implementation cannot determine its release version
- **THEN** it may omit `server_version` while returning the API contract `version`
