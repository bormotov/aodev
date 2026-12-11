# HTTP API Server Delta

## MODIFIED Requirements

### Requirement: Optional static web hosting

The server SHALL accept `--web-dir` and `[server] web_dir` for an optional directory of built static UI files. When an effective directory is available, it SHALL serve the UI at `/` and assets outside `/v1`. CLI configuration SHALL override environment and file configuration. In the absence of an explicit setting, the regular server command SHALL use the WebUI bundled in the installed package when present.

#### Scenario: Serve an installed build

- **WHEN** a valid web directory is configured
- **THEN** the root serves its index and asset requests serve files from that directory
- **AND** `/v1` continues to route to the API

#### Scenario: Hosting is disabled

- **WHEN** no web directory is configured and the server has no packaged WebUI available
- **THEN** the server does not serve a UI and unmatched routes follow the routing error requirements

#### Scenario: Use the packaged WebUI by default

- **WHEN** a user runs `aodev serve` from the installed wheel without setting a web directory
- **THEN** the server serves the packaged WebUI regardless of the working directory
- **AND** the packaged path is not written to the user's managed configuration as an explicit setting

#### Scenario: Override the packaged WebUI

- **WHEN** the installed package contains a WebUI and the user explicitly configures a web directory
- **THEN** the server uses the explicit directory with the existing configuration precedence and validation
