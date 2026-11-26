# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Update `api/openapi.yaml` and the corresponding JSON Schemas for the `built-in-skills` capability, catalog opt-in, built-in origin and scoped metadata, qualified reference, and `disk_skills.built_in_roots` managed setting. Regenerate the Python API models and verify with `just api-lint`.
- [x] 1.2 Add capability-gated HTTP conformance coverage for catalog requests with and without opt-in and for attachment round-trips. Exercise built-in entries using a regular server with temporary configured sources and keep the deterministic conformance profile independent of application files.

## 2. Configuration and file discovery

- [x] 2.1 Add the application-relative default and ordered root setting to layered configuration, validation, managed patch and snapshots. Document the setting in `docs/aodev.example.toml` and verify default location, overrides, empty lists and absolute-path validation in configuration tests.
- [x] 2.2 Extend the shared scanner and startup catalog for the built-in origin. Verify both Markdown layouts, stable logical references, canonical root deduplication, configured root order, missing or rejected sources, and safe logging in Skill discovery tests.

## 3. Attachments and turn resolution

- [x] 3.1 Extend `SkillRef` and attachment validation and reuse the current disk-reference storage in both stores. Verify canonical encoding, managed namesakes, save and reopen, legacy managed-subset edits, retention of removed references, and global and workspace-bound agent selection.
- [x] 3.2 Wire the effective roots into regular server and CLI turn composition. Verify project, workspace, global and built-in precedence across eligible attachments, legacy name lookup, exact built-in selection, contexts without a workspace, integration namesakes, and live content changes in resolver and entry-point tests.

## 4. Catalog API and WebUI

- [x] 4.1 Add built-in catalog entries and attachment validation using the existing startup and contextual catalog paths. Verify filtering before pagination, agent and project selectors, no-workspace discovery, unknown and retained references, managed CRUD isolation, and a restart with updated files and intact user data in HTTP tests.
- [x] 4.2 Regenerate the WebUI client from OpenAPI and extend the Skills browser and Agent picker with opt-in requests, Built-in labels, read-only rows and qualified selection. Verify same-name variants, workspace-bound ordering and save/reopen, duplicate catalog references, and legacy requests in WebUI tests. Run `just web-gen-check`.
- [x] 4.3 Update `AGENTS.md` with the final configuration, discovery and precedence rules. Run `just py-lint`, `just py-test`, `just web-lint` and `just web-test`, and run the affected HTTP conformance checks against a fixture-enabled regular server.
