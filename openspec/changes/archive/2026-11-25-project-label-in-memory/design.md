# Design

## Context

`MemoryRecord` currently carries an ID and text. The asynchronous `Memory` protocol exposes `recall` and `remember`. The CLI composition and regular server both use `StubMemory`, which returns a deterministic synthetic record and discards writes. There is no memory table in the session database. `AgentLoop` already loads the stored session before its one recall, and the HTTP event mapper exposes recall attribution without serializing records.

## Goals / Non-Goals

- Use the stored session as the source of project identity while keeping memory as a single shared resource.
- Apply scope to content matches before the result limit. Keep turn recall read-only and keep the stub's development and conformance behavior.
- Keep provision of a persistent backend and operator-facing configuration surfaces outside this design.

## Decisions

### Use the persisted project ID as the label

Add a nullable `project_id` to the internal memory record, defaulting to absent for old callers and readers. Let the memory write boundary accept the originating session context and derive the label there, using the stored session's ID reference. A standalone, non-session write creates global memory. Project names and resolved Skill directories can change or be unavailable, while the opaque project ID continues to express the session's association.

### Keep scope selection distinct from content matching

Use a typed scope with `project` and `all` values. Pass the project ID and effective scope as keyword inputs to recall while retaining its existing query and limit. For stored-record adapters, apply the shared scope policy to matches in their existing order. In `project`, retain the project's and global matches in that order of relevance. In `all`, use a stable partition that puts matching project records first. With no session project, use the original match order. Push the equivalent policy into any future backing query that needs it. Filtering or ranking only the original top results could hide eligible records and leave slots empty.

### Resolve one internal setting in both runtime paths

Define one typed runtime default, `project`, and thread its value through CLI graph construction and the HTTP turn runner to `AgentLoop`. The loop resolves projectless recall to `all` using the loaded session. Internal callers can select `all` explicitly for an individual query. A later System page change can bind its control to the same setting. Per-agent and per-workspace settings would introduce additional precedence for a shared policy.

## Risks / Trade-offs

- The shipped runtime has no stored records → verify label assignment, filtering, stable ordering, and the limit with a contract test adapter that exercises the shared policy. Extend `StubMemory` to accept scope context while retaining its exact deterministic echo and no-op write.
- A project can have no directory, or its directory can disappear → use `Session.project_id` directly for memory, independent of Skill context fallback.
- A record object now carries internal metadata → keep prompt assembly text-only and exercise the existing HTTP event mapper and producer identity in regression checks.

## Migration Plan

Existing records with a missing or null label are read as global. The repository's stub has no stored records, so this change needs no SQLite schema migration or backfill. The in-repository change can be rolled back without a database restore.
