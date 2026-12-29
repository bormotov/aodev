# Tasks

## 1. Compatibility contract and fixtures

- [x] 1.1 Document the supported range in the OpenAPI compatibility description and update the deterministic fixture versions in api/CONVENTIONS.md. Regenerate affected models and client types and run `just api-lint`.
- [x] 1.2 Update the capability-gated HTTP conformance tests to assert enablement, reported version and range for 2.5.0, and the existing 409 problem with version and range for 1.16.1. Retain the unavailable-CLI case.

## 2. Python integration

- [x] 2.1 Update core's supported range, the server predicate and the stub and conformance probes. Exercise both range boundaries, later patches, build metadata, prereleases and malformed output in core and probe tests using the observed 2.5 JSON shape.
- [x] 2.2 Update server HTTP tests to verify rejection on a stale recheck after a downgrade and successful reads after installing 2.5.x again with the stored opt-in flag intact. Ensure install location stays out of responses.
- [x] 2.3 Align task parsing with OpenSpec 2.5 checkbox markers. Cover empty, padded, unknown and nested items in active and archive reads and assert that summary counts agree with detail and the CLI.
- [x] 2.4 Document the CLI upgrade in docs/server-resources.md. Run `just py-lint`, `just py-test`, `just conformance-py`, `just docs-memory` and `just docs-memory-check`.

## 3. Client and integration checks

- [x] 3.1 Refresh the project and session OpenSpec test data and web/scripts/web-shots.mjs. Verify the supported CLI label and incompatible-version message with WebUI unit tests, WebUI lint, generated-client check and the OpenSpec browser tests.
- [x] 3.2 With a real stable 2.5.x CLI on the server PATH, enable a temporary project containing a CLI-created spec-driven change. Compare the API's compatibility, artifacts and task totals with CLI output, then archive the change and verify the archive detail through HTTP.
