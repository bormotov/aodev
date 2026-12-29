# Design

## Context

The core exports the range shown to clients. The server separately checks the major version. The production probe runs `openspec version --json` in the project directory. OpenSpec 2.5.0 reports schemaVersion 1, a top-level version and an install object with scope and location. The repo-local spec-driven scaffold still records schema and creation date in `.openspec.yaml`.

## Goals / Non-Goals

Keep enablement, cached reads and diagnostics consistent across the server and the WebUI. This upgrade covers the existing repo-local integration. External planning stores, additional workflow features and changes to action dispatch are outside its scope.

## Decisions

- Define the supported release line once and derive both the display range and predicate from it. Match a complete stable version, including optional valid build metadata. Preserve the reported text for display. A major-only comparison would also enable untested 2.x minors.
- Keep the bounded JSON probe, its cache and the existing error mapping. Read only the public compatibility fields. A plain-text version probe would lose install scope, and returning the full install object would expose host paths.
- Keep HTTP conformance deterministic through the server's existing fixture probe. Supplement it with a smoke check against a real 2.5.x CLI and a repo-local change to catch drift in command output or file layout.

## Risks / Trade-offs

- Previously enabled projects can have a 1.x CLI on the server PATH. Preserve the stored opt-in flag, return the compatibility problem on a fresh read and allow access again after the CLI upgrade and cache refresh.
- Tests and screenshot fixtures contain hard-coded 1.x successes. Update them alongside the server fixture and assert the displayed version and range from the response.

## Migration Plan

Install a stable OpenSpec 2.5.x release on the server PATH when deploying this change. Verify the version from a project directory and read an enabled project after the compatibility cache expires. Rolling back requires restoring the former aodev and CLI versions together. Project records and files require no migration.
