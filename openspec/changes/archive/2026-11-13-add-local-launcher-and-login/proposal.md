# Proposal

## Why

Starting the server and UI, connecting on each visit, and recovering from invalid URLs add friction to local use. A secure default and a single launcher should make trying the application straightforward without exposing an unauthenticated loopback API.

## What Changes

- Add `just up` and `just dev` supervised launchers with build freshness, readiness, browser opening, and coordinated shutdown.
- Complete default local bearer authentication, token management, login links and loopback Host validation. **BREAKING**: clients that relied on unauthenticated loopback access must provide a token or explicitly opt out on loopback.
- Make the UI consume fragment login links, persist credentials, connect automatically, handle authentication failures and provide sign-out.
- Provide negotiated server routing error pages and useful UI and missing-session views; document the additive `invalid_host` problem code.
- Update quick-start and agent documentation. OAuth, accounts, HTTPS, distribution packaging and Windows are out of scope.

## Capabilities

### New Capabilities

- `dev-launcher`: Build and supervise the local application and development processes.

### Modified Capabilities

- `http-api-server`: Local authentication, Host validation, server launch and routing error behavior.
- `http-api-contract`: Document the additive invalid-host problem code.
- `webui`: Frictionless login, connection recovery and not-found views.
- `cli`: Token management and browser-opening server options.
- `api-conformance`: Verify applicable contract-visible behavior with and without a bearer token.

## Impact

Affects `devtools`, Python server, WebUI, `api`, justfile and documentation. Existing token-related configuration is partially present but middleware currently reads the environment directly, so implementation must reconcile the effective credential with the actual request path. No new runtime dependency is planned.
