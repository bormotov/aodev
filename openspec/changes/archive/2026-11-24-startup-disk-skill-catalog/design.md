# Design

## Context

`aodev serve` resolves layered configuration before constructing the HTTP app. The default workspace comes from `[workspace].root`. Project directories currently enter discovery through an explicit turn `SkillContext`. The disk scanner logs candidates before retaining the last matching definition within each root. The Skills screen shares its managed list query with the Agent attachment picker.

## Goals / Non-Goals

The startup scan supplies a browse-only inventory. Its input is the effective server configuration and its lifetime is one server process. Turn discovery keeps its own active context and reads current files each time.

## Decisions

### Root configuration

Use the effective `[workspace].root` automatically. Add optional absolute path arrays under `[disk_skills]` for `workspace_roots` and `project_roots`. Each array follows standard configuration precedence as a single value. An empty array clears that layer's additional roots. Explicit lists let operators select project directories without requiring project resource records or affecting the default workspace for agent tools. Keep the existing workspace path validation. Validate additional roots as absolute paths and handle their filesystem availability during the scan so a missing catalog root can be logged without blocking unrelated sources. Include the options in existing configuration validation, source reporting, and redaction.

### Discovery and startup wiring

Extract the existing per-source walk and parser into a shared discovery path that yields every valid candidate with source metadata and observes traversal outcomes. Keep the current per-root winner projection for `resolve_effective_agent`, preserving candidate order, IDs, logging, and fallback. Record individual candidate logs at the common boundary. For startup only, summarize each expected source after the walk. Use the canonical scope root for containment and deduplicate by role and canonical root. Missing roots still yield a summary for each expected source. Distinguish completed scans with zero valid definitions from missing, inaccessible, rejected and incomplete scans. Count valid candidates before any resolution by name.

Build the catalog once in the regular `serve` branch after configuration and logging are ready. Pass the resulting immutable metadata to `create_app`, where a supplied empty snapshot still enables the feature. This places filesystem work before requests and gives cursor pagination a stable view. The conformance profile omits the scan. Filesystem-backed tests can build a regular app with controlled temporary roots.

### Catalog and UI

Add a separate authenticated `GET /v1/disk-skills` with the normal cursor contract and capability discovery. Existing managed CRUD and attachment queries keep their current semantics. Use opaque catalog IDs derived from scope role, canonical root, source layout and relative file identity, with a reserved catalog namespace disjoint from managed IDs. Use an opaque scope ID plus a compact label derived from the root directory name. Include the source layout and relative file path to distinguish files within a scope. Absolute file paths are available in the startup log. Keep only metadata in the API snapshot and discard parsed instruction bodies after building it.

Add a disk query scoped to the current connection and the `disk-skills` capability. Use the existing Skills page controls and styles for the independent catalog list and status. Keep the managed query shared with the Agent attachment picker.

## Risks / Trade-offs

- A file can change after startup → document snapshot timing in the section and keep using live discovery on turns.
- Startup reads several directory trees → reuse the discovery depth and containment rules and scan a canonical root once per role.
- Partial filesystem failures can look like empty sources → observe traversal and file-access errors and report an explicit outcome with the number of valid definitions collected.

## Migration Plan

Ship the optional v1 API and UI capability together. Existing configurations automatically contribute their configured default workspace. Operators can add roots through TOML and restart. Reverting the binaries and the optional TOML options requires no data migration.
