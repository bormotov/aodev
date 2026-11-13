# Spec Delta

## MODIFIED Requirements

### Requirement: Errors are problem documents
Errors SHALL use `application/problem+json` and carry the contract `code`, except negotiated HTML for unmatched routes and disallowed methods. Domain failures MUST map to contract codes. An unmatched route returns `404 not_found`, a wrong method `405 method_not_allowed`, and an unexpected failure `500 internal_error` without leaking internal details.

#### Scenario: Domain failure maps to a code
- **WHEN** an operation targets an unknown session
- **THEN** the response is a problem document with `session_not_found`

#### Scenario: Unmatched route
- **WHEN** a request targets a path no operation defines without preferring HTML
- **THEN** the response is a problem document with `not_found`

#### Scenario: Unexpected failure hides internals
- **WHEN** an unhandled exception occurs while serving a request
- **THEN** the response is `500 internal_error`
- **AND** the body contains no traceback or exception text

### Requirement: Bearer authentication is enforced where required
Operations that declare bearer security SHALL require a valid token by default, including on loopback. The configured environment token takes precedence over a persistent local token; comparison MUST be constant time. Missing or wrong credentials return `401 unauthorized` with `WWW-Authenticate: Bearer`. `getInfo` and backend reads remain public. Explicit `--no-auth` disables authentication only on loopback; conformance mode uses it.

#### Scenario: Missing token
- **WHEN** a token is configured and a secured operation is called without it
- **THEN** the response is `401 unauthorized` with `WWW-Authenticate: Bearer`

#### Scenario: Public operations stay public
- **WHEN** a token is configured and `getInfo` is called without it
- **THEN** the request succeeds

#### Scenario: Local token persists
- **WHEN** the server starts without an environment token
- **THEN** it creates a random token beside the database with mode 0600 if absent and reuses it on later starts

#### Scenario: Rotation while running
- **WHEN** the local token is rotated
- **THEN** subsequent requests using the old token fail and the new token succeeds without restarting the server

### Requirement: Optional static web hosting
The server SHALL accept `--web-dir` and `[server] web_dir` for an optional directory of built static UI files. When configured, it SHALL serve the UI at `/` and assets outside `/v1`. CLI configuration SHALL override environment and file configuration.

#### Scenario: Serve an installed build
- **WHEN** a valid web directory is configured
- **THEN** the root serves its index and asset requests serve files from that directory
- **AND** `/v1` continues to route to the API

#### Scenario: Hosting is disabled
- **WHEN** no web directory is configured
- **THEN** the server does not serve a UI and unmatched routes follow the routing error requirements

## ADDED Requirements

### Requirement: Loopback Host validation
On a loopback bind the server SHALL accept loopback host names and configured `[server] allowed_hosts`, rejecting other Host values with `400 invalid_host`.

#### Scenario: Rebinding host rejected
- **WHEN** a loopback server receives a request with an unapproved Host
- **THEN** it returns `400` with problem code `invalid_host`

### Requirement: Public routing error negotiation
Unknown paths and disallowed methods SHALL return 404 or 405 without credentials. When Accept prefers HTML the server SHALL return a self-contained script-free page with a restrictive CSP and a link to `/` if UI hosting is enabled, otherwise identify itself as an API server. Other requests SHALL retain problem JSON.

#### Scenario: Browser navigation fails
- **WHEN** a request preferring HTML targets an unknown path while a UI is hosted
- **THEN** it receives a 404 HTML page linking to `/` without authentication

#### Scenario: API request uses wrong method
- **WHEN** an unauthenticated JSON request uses an unsupported method on a known route
- **THEN** it receives a 405 problem document with `method_not_allowed`
