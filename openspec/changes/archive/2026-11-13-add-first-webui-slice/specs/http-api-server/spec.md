# Spec Delta

## ADDED Requirements

### Requirement: Optional static web hosting
The server SHALL accept `--web-dir` and `[server] web_dir` for an optional directory of built static UI files. When configured, it SHALL serve the UI at `/` and assets outside `/v1`; when absent, existing behavior SHALL remain unchanged. CLI configuration SHALL override environment and file configuration.

#### Scenario: Serve an installed build
- **WHEN** a valid web directory is configured
- **THEN** the root serves its index and asset requests serve files from that directory
- **AND** `/v1` continues to route to the API

#### Scenario: Hosting is disabled
- **WHEN** no web directory is configured
- **THEN** the server does not serve a UI and existing API and unmatched-route behavior is unchanged

### Requirement: Static hosting is confined and protected
Static files SHALL be publicly retrievable even when API bearer authentication is enabled, SHALL be confined to the configured directory, and SHALL carry a restrictive Content-Security-Policy that supports the UI and configured API connections without inline scripts or remote images. API authentication SHALL remain unchanged.

#### Scenario: Token-protected deployment serves the UI
- **WHEN** a browser requests the UI without a token on a token-protected server
- **THEN** the UI is served with the CSP
- **AND** a protected API operation without a token returns 401

#### Scenario: File escape is requested
- **WHEN** an asset path or symlink resolves outside the configured directory
- **THEN** the server does not serve the outside file
