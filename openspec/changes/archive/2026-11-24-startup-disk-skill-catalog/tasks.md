# Tasks

## 1. API contract

- [x] 1.1 Define `disk-skills`, `listDiskSkills`, pagination and the metadata schema in OpenAPI. Regenerate Python API models and WebUI types using the repository generators. Verify `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated HTTP conformance cases for authorized listing, bearer challenges, and page shape and cursor behavior. Exercise them against a regular server with controlled entries and verify the existing conformance profile skips the optional cases.

## 2. Startup discovery and server integration

- [x] 2.1 Add the two catalog root arrays to layered configuration, validation and sanitized configuration reporting. Document them in `docs/aodev.example.toml` and update the disk Skill startup guidance in `AGENTS.md`. Verify precedence, absolute path validation, and the existing default workspace behavior with configuration tests.
- [x] 2.2 Reuse the discovery walk for candidate metadata and per-source startup summaries. Test flat and package layouts, canonical root deduplication, shadowed definitions, populated and empty sources, missing or rejected locations, partial traversal, and log redaction. Run the existing discovery and turn-context tests to verify live precedence and fallback.
- [x] 2.3 Build the snapshot in regular startup, wire the route and advertise the capability. Verify HTTP tests for empty and paginated snapshots, same-name entries, auth, data minimization and rejection of catalog IDs by managed operations. Verify startup tests for multiple configured roots, an unchanged snapshot after a disk edit, and no conformance scan.

## 3. Skills screen

- [x] 3.1 Add the independent Disk Skills section, source and scope metadata, visible Read-only labels and snapshot timing. Verify focused WebUI tests for older servers, duplicate names, loading, empty and failure states, pagination and managed actions. Use the existing Skills screenshot fixtures to review the layout at a narrow width and in both themes.

## 4. Integration checks

- [x] 4.1 Start a regular server with workspace and project fixtures. Confirm the logs account for all configured locations, the Skills page shows both catalogs, and a post-start edit is visible to the next applicable turn. Restart and confirm the disk catalog then reflects the edit. Run the relevant Python, WebUI, and conformance checks.
