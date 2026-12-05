# Design

## Context

Chat currently loads paginated messages, submits to the literal v1 turn endpoint, and follows turn SSE for inference progress. The existing command API provides an effective catalog, a command-aware v2 submit route, paginated invocation history, and a session-level SSE feed shared with change-plan review. SQLite already joins the template invocation to its user message when decoding stored messages. The message DTO mapper currently omits that stored command provenance. The template expander returns only plain text, so the UI cannot recover exact quoting, separators, or substitution positions from the expansion.

## Goals / Non-Goals

**Goals**

- Reuse the server's command admission, source resolution, authorized history, and normal template turn lifecycle.
- Keep transcript rendering faithful after refresh, replay, and upgrades.

**Non-Goals**

- Changes to template syntax, command precedence, system action execution, or the text submitted to inference.
- A new catalog, history, or event transport.

## Decisions

### Use the existing composer and command-aware submit route

Fetch all catalog pages for the current connection and session when slash completion opens, with a refresh on subsequent opens so live definitions can change. Match a case-insensitive prefix of the command name for discovery, preserving the canonical case on selection and server submission. Use a listbox with an announced active option while focus stays in the textarea. Selection inserts the canonical slash name followed by a space and waits for a separate send. Leading double slash closes the list. Keep the existing key behavior when the list is closed or the input method is composing.

Send composer text unmodified to `submitSessionInput` through an authenticated client using the API root and the generated path that already contains `/v2`. This lets the server parse the exact line and apply escaping. A small first-character check controls whether the backend override is applicable. Keep a chosen override available for the next ordinary turn when sending a command. Reuse the v1 path on servers without the capability. The structured invoke endpoint is another supported API entry point, but choosing it in the composer would require splitting the command line in the browser and would lose the exact separator.

For ordinary turns, reconcile optimistic text by the returned user message ID using the server's escape semantics. For a template receipt, attach the existing turn stream and refresh messages immediately for the linked user message and expansion. A pending template row can use the receipt and submitted line until the stored message arrives. For a system receipt, track the invocation by ID and refresh command history independently of turn state. Preserve rejected drafts and surface the server problem, including command conflicts that have no active model turn.

### Use one command row per admitted invocation

Keep command history independent of change-plan capability. Use the authenticated session-stream helper for live command updates, then reconcile with all invocation pages when the stream opens, reconnects, or loses its cursor. A fresh stream starts at the current tail, so refresh durable history after opening it to close the gap. Poll durably while known actions are running if SSE is unavailable. Treat receipts and events as updates keyed by invocation ID and retain terminal states across stale responses and replay.

Attach template rendering to the existing user-message ID and retain user styling and normal assistant, tool, and question grouping around it. Interleave system rows using admission timestamps without reordering the stored message list. Preserve each endpoint's order for timestamp ties and use a stable cross-list tie rule of messages before system rows at equal timestamps. Updates to an outcome keep its admission position. Use the typed result variants for compaction, search, and help. Display system commands as `/name` plus source and result because authorized system history excludes raw arguments. Render excerpts, failures, labels, and template text as literal text.

### Record presentation metadata at expansion time

Extend template provenance with optional display metadata for the original slash line, inserted argument ranges, and default marker positions. Capture the exact shorthand input before parsing. Format a slash line from the structured name and supplied arguments for structured invocations. Use the existing server expansion pass to collect annotations as it emits text, including the appended argument block. This handles repeated arguments, Unicode, positional joining, and text that happens to match an argument. Ranges and marker positions refer to Unicode code points in the stored expansion, with ranges using inclusive starts and exclusive ends. Multiple empty placeholders can share an offset and retain their order. Store zero-length marker positions only when the argument string is absent or whitespace-only. Partially filled templates keep missing values empty.

Add a nullable metadata field alongside the existing template invocation-to-message linkage and write it in the same admission transaction as the expanded message, turn, and invocation. Carry it through both session stores. Project it through authorized `listMessages` reads along with existing template provenance. Keep receipt and command event/history projections limited to their existing fields. The browser can use the stored text and supplied annotations without reopening the current template or reimplementing argument parsing. When the metadata is absent or unusable, render the recorded command name, source, and unannotated expansion.

## Risks / Trade-offs

- Session streams and paginated history can overlap → reconcile by stable invocation and message identities, and ignore responses from a previous session or connection.
- Raw template command lines can contain sensitive input → apply normal session message access and deletion, and keep the metadata out of command receipts, invocation history and events, inference input, and diagnostic logs.
- Browser code-unit indexing can misplace Unicode highlights → interpret annotations in the specified code-point unit and cover quoted, multiline, and non-ASCII cases.
- Existing API implementations may return basic provenance only or omit it → use message linkage from invocation history when available and fall back to the stored text when annotations are absent.

## Migration Plan

Update the shared schema and generated clients before using the optional field. Add an additive SQLite migration from session schema 22 with the existing backup convention. Leave earlier invocations' display fields null. Old clients ignore the new field. New clients use command history on any server advertising `session-commands` and show legacy template rows with the existing data. To roll back the database migration, stop the service and restore the verified pre-migration backup with matching older code, accounting for writes made after the upgrade.
