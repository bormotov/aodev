# Tasks

## 1. API contract and conformance

- [x] 1.1 Add `enabled` to the backend PATCH schema and describe the option, startup diagnostics and restart behavior in the OpenAPI contract. Regenerate Python models and WebUI API types. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add HTTP-only conformance coverage for boolean rows by backend ID, atomic rejection of strings and numbers, revision-checked writes in both directions and managed reset. Run mutating cases against a disposable regular server using the writable configuration fixture.

## 2. Managed setting and startup

- [x] 2.1 Resolve and validate `enabled` as per-ID metadata in TOML and PATCH. Test legacy defaults, explicit `true` and `false`, layer precedence, kind changes and a configured ID from an explicit file. Document the setting in the example TOML and repository guidance.
- [x] 2.2 Project the running boolean, winning source and managed pending state through the existing GET, PATCH and inventory sanitation paths. Verify with API tests for pending `false`, pending `true`, removal, an explicit override and preservation of unrelated entries.
- [x] 2.3 Apply the flag in backend construction. Verify that a disabled provider factory is skipped, its ID and configuration reason remain visible in backend detail and readiness, and a targeted turn fails with `unavailable`. Include disabled default and existing-session selection, plus enabled Apple backend prerequisite checks and their separate runtime reason.

## 3. WebUI

- [x] 3.1 Register the boolean editor for `key: ["enabled"]` on backend rows. Verify that the editor stages both values for the chosen ID with the current ETag, handles reset, preserves the runtime reason and disappears when managed editing is unavailable. Cover default, managed and explicit winning sources in System tests.

## 4. Integration

- [x] 4.1 With a disposable regular Python server, stage `false`, confirm the unchanged running value, restart and confirm failed readiness and unavailable generation. Stage `true`, restart and confirm normal stub generation resumes. Run the affected Python tests and lint, HTTP conformance and WebUI checks.
