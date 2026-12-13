# Spec Delta

## MODIFIED Requirements

### Requirement: Connect to a compatible API
The UI SHALL attempt the same-origin API on startup and offer an API base URL and bearer token when connection needs intervention. It SHALL show the implementation, API contract version, optional server release version and capabilities returned by `getInfo` on System only, and distinguish unreachable servers, unauthorized responses and unsupported API versions. After authentication it SHALL resolve the requested route, including the startup landing route.

#### Scenario: Connect to a compatible server
- **WHEN** a user connects to a reachable supported API
- **THEN** the UI opens the requested route or resolves the startup landing route
- **AND** server identity and capabilities are available on System only
- **AND** the API contract version and any reported server release version are identified separately

#### Scenario: Public info does not authenticate
- **WHEN** `getInfo` succeeds but a protected operation returns 401
- **THEN** the UI returns to sign-in and requests valid credentials

#### Scenario: Server unreachable
- **WHEN** startup cannot reach the API
- **THEN** the UI offers retry and explains how to start the server

## ADDED Requirements

### Requirement: System snapshot identifies the UI build
The System snapshot SHALL show the API contract version, the server release version when supplied by `getInfo`, and the WebUI release version with distinct labels. It SHALL show build time and source commit when those values are available in the running UI build, and SHALL clearly show unavailable values when they cannot be determined.

#### Scenario: Show API, server and UI versions
- **WHEN** the System snapshot is displayed and `getInfo` includes `server_version`
- **THEN** the snapshot labels `version` as the API version, displays `server_version` as the server version, and displays the WebUI release version separately

#### Scenario: Server release is not reported
- **WHEN** `getInfo` omits `server_version`
- **THEN** the System snapshot marks the server version as unavailable without substituting the API version

#### Scenario: Show known build metadata
- **WHEN** the WebUI build includes a build time and source commit
- **THEN** the System snapshot displays those values with distinct labels

#### Scenario: Build metadata is unavailable
- **WHEN** the WebUI build cannot determine its build time or source commit
- **THEN** the System snapshot marks the unavailable value explicitly
