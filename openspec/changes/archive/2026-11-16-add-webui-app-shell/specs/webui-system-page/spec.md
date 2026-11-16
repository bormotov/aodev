# WebUI System Page

## Purpose

Expose a truthful, manually refreshed snapshot of the connected platform and its configured inference backends.

## ADDED Requirements

### Requirement: Runtime snapshot
System SHALL show a timestamped snapshot of API-provided implementation name, API version and capabilities, configured backends, connection information and UI version. Implementation version, build time and commit SHALL appear only when available. Refresh SHALL fetch a new snapshot manually; the page SHALL NOT poll.

#### Scenario: Refresh snapshot
- **WHEN** the user activates Refresh
- **THEN** the page fetches current info and backends and shows the new snapshot time

#### Scenario: Information unavailable
- **WHEN** the API or build does not supply an optional value
- **THEN** the UI does not invent that value

### Requirement: Backend cards and details
System SHALL show each listed backend's id, kind, model when present and node when present, with a link to a backend detail page. The detail page SHALL fetch the backend by id and offer a breadcrumb back to System.

#### Scenario: Optional node
- **WHEN** one backend has a node and another does not
- **THEN** the node is displayed only for the backend that supplies it

### Requirement: Manual backend check
Both the backend card and detail page SHALL provide a manual Check action and display the returned readiness status and detail. Request failures SHALL be shown as errors and SHALL NOT be represented as successful checks.

#### Scenario: Backend not ready
- **WHEN** Check returns `ok: false` with a detail
- **THEN** the page shows the failed readiness result and its detail

#### Scenario: Check request fails
- **WHEN** the check request fails
- **THEN** the page shows a retryable error

### Requirement: Connection and interface information
System SHALL show the configured base URL, whether a token is in use, current connection state and available UI build metadata without revealing the token. The sidebar indicator SHALL reflect the outcome of recent API requests and SHALL NOT claim individual component health.

#### Scenario: Request failure
- **WHEN** the most recent API request fails
- **THEN** the connection indicator reflects the failure without asserting backend health
