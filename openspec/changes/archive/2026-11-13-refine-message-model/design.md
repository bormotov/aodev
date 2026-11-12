# Design

## Context

The current message is a single role-tagged dataclass with string content; SQLite schema version 2 stores that string and uses WAL. The API exposes `created_at` and its events already define a `part` discriminator although Python emits text only. The first WebUI has not yet been built. Its current plan assumes this change comes first; reconcile that plan, then implement and sync it against the current contract before this retrofit.

## Goals / Non-Goals

**Goals:** Preserve history safely, separate persisted reasoning from inference prompts, and update every repository client in one coordinated breaking contract revision.

**Non-Goals:** Parse inline model tags, implement multimodal content, or display timestamps in the UI.

## Decisions

- Model immutable `UserMessage`, `AssistantMessage`, `ToolMessage`, and prompt-only `SystemMessage` as a role-tagged union. Content is an ordered tuple of `TextPart`, `ReasoningPart`, or storage-origin `UnknownPart` containing the original JSON object. Validate known part and role combinations at construction; allow opaque unknown parts only on deserialization so future stored data survives. `text` joins text parts in order. This is preferable to a single class with optional fields because impossible combinations are rejected.
- Accumulate text and reasoning deltas in order, coalescing adjacent equal kinds, while retaining complete tool calls. A final chunk and completion carry optional model and usage; each model call yields an assistant message with `GenerationInfo`, effective backend id (including per-turn override), optional finish reason, model, usage and elapsed injected-clock duration. Strip reasoning and unknown parts both at the loop prompt boundary and in adapter mapping. Keep partial cancellation behavior unchanged.
- Ollama maps its separate thinking field to reasoning and passes configured `think`; verify current official Ollama documentation at implementation time and test actual wire shapes. llama.cpp reports the resolved model file name and leaves inline tags as text. Stub and conformance profiles implement `/think` deterministically; avoid logging reasoning above DEBUG.
- Update the API source and schemas before implementation, per contract-first workflow. Use role-discriminated schemas and explicit extensible unknown-part fallback that does not overlap known types; requests accept text-only parts and reject unknown fields. Preserve `created_at`, which is already exposed. Regenerate server DTOs and web types rather than edit generated files. Verify existing events and `tool.returned` payload against the resulting schema, not assumptions. The explicit user request makes this a one-time in-place breaking v1 revision; existing external clients would invalidate that premise and require a new compatibility decision. Afterwards v1 evolution is additive only.
- Migrate the next SQLite version using a consistent SQLite backup API, not a raw copy of a WAL database. Create and verify a protected backup next to the original without overwriting an existing backup; fail closed on any backup error. Coordinate concurrent open/migration, run table rebuild and version bump atomically, preserve indexes, foreign keys, sequence ids, timestamps, messages and turn references. New empty and in-memory databases need no file backup. Restore the backup only while the server is stopped, and note that restoring loses post-migration writes. A downgrade cannot open the new schema; unknown-part round-trip applies when data is read by code that supports this schema version, not arbitrary older schema versions.
- For legacy rows that cannot satisfy the new role invariants, the user chose conversion with loss of incompatible fields: retain text, ids, timestamps and order; discard tool-call fields belonging to a different role, and convert stored `system` messages or `tool` messages without a call id to user messages. Report counts without message content. The required pre-migration backup retains the original rows.
- Keep existing session show and export semantics while adding reasoning controls and metadata. JSON exports retain opaque parts; Markdown uses a quoted reasoning block. Update the WebUI's generated types, renderer and streaming reducer to the actual contract and exercise `/think` through the real conformance server.
- Implement contract and conformance first, followed by domain/store/loop and adapters, server and CLI, then UI. A coordinated branch can contain intermediate commits whose whole suite is temporarily red because the contract and implementations change together; do not claim every commit is green unless a compatibility bridge is actually supplied. Test each layer as it becomes coherent.

## Risks / Trade-offs

- [Breaking v1 and sequencing] → Confirm no external consumers before apply; synchronize UI and server deployment. Update the earlier WebUI plan first to remove the cycle.
- [User data loss] → Consistent WAL-aware verified backup, atomic migration and tests using genuine old databases and injected failures.
- [Reasoning exposure] → Never replay to models or log above DEBUG; display collapsed but acknowledge storage retains sensitive content.
- [Unknown parts vs validation] → Distinguish strict user input from opaque persisted forward-compatible output; test both boundaries.

## Migration Plan

Complete the first WebUI and synchronize its spec. Validate the external-client premise, then implement and test the contract-first retrofit. Back up existing databases automatically before migration and deploy the API and UI together. Roll back only with the pre-migration database and prior binaries/assets, after stopping writers; retain or export newer data before restoration.
