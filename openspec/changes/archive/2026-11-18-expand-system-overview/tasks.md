# Tasks

## 1. Contract and conformance

- [x] 1.1 Add the protected optional inventory operation, capability, extensible schemas and examples to `api/`. Verify `just api-lint` and generated schema checks.
- [x] 1.2 Add capability-gated HTTP conformance tests for the operation, response schema, defaults and authentication. Verify them against the conformance server.

## 2. Python implementation

- [x] 2.1 Capture the startup config snapshot and sanitize known fields with a conservative allowlist. Test secret fields, nested unknowns, URL credentials, environment references, absent config and changes after startup.
- [x] 2.2 Supply actual storage, memory, backend and tool inventory from composition to the protected endpoint. Test SQLite and in-memory stores, tool availability, authentication and unsupported or unknown details. Update operator documentation and AGENTS.md for the new API behavior.

## 3. WebUI

- [x] 3.1 Regenerate API types and display inventory and sanitized configuration with loading, unavailable and older-server states. Test refresh, authentication and safe text rendering.
- [x] 3.2 Replace backend cards with compact accessible rows retaining details and readiness checks. Test interactions, responsive layout and both themes. Update UI guidance if needed and review `just web-shots`.

## 4. Integration

- [x] 4.1 Run `just api-lint`, Python lint and tests, WebUI generation check, lint, tests, build and end-to-end checks. Run conformance against the Python server and resolve failures.
