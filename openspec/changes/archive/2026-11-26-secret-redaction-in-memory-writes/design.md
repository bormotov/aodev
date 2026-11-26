# Design

## Context

`aodev_core.memory.MemoryService` already owns scope, provenance and write timestamps. The v2 HTTP handlers and the CLI and server memory tools use it. A lifecycle save invokes the same tools. SQLite owns atomic duplicate detection and full-text indexing. The two retired v1 write routes return `410` before reaching the memory service. See [the proposal](proposal.md) for the motivation.

## Goals / Non-Goals

- Keep write-time redaction in the harness for every backing store and preserve SQLite's existing transaction and indexing behavior.
- Give each caller a warning tied to its own write attempt, including duplicate reuse. Keep the warning out of persistent entry data and preserve the existing read and recall formats.
- Keep the supported rule format in bundled data. Runtime rule editing and a new managed configuration surface are outside this design.

## Decisions

### Sanitize at the storage handoff

Apply redaction in `MemoryService.add` before constructing `MemoryInput` and in `MemoryService.update` before constructing a `MemoryPatch` with supplied text. Keep trusted context resolution and existing field validation. A metadata-only patch forwards no text. Leave `SQLiteMemory` and alternate storage adapters responsible for storing what the harness supplies. Putting the detector in adapters would require each backend to enforce the same rule. Putting it in route or tool handlers would require each new write path to remember to apply it.

Pass sanitized text to the existing `add_if_absent` operation so the duplicate lookup and insert remain atomic across runtimes. Duplicate reuse preserves the existing record's metadata, provenance and timestamps. Keep the current update eligibility check and allow updates to produce identical stored text, as they can today. FTS triggers index the text received by the adapter. Reads, digests and tool presentation continue to consume stored records through their existing paths.

### Bundle and validate declarative rules

Ship a versioned TOML resource in `aodev_core` and load it from package resources. The standard library provides the TOML parser. Each rule declares a stable lowercase kind identifier, a pattern, and the secret capture to replace. Whole-block rules capture the entire private key. Assignment and connection-string rules capture credential values so surrounding labels, hosts and other context survive. Adding a rule within the supported format requires a catalog update and deployment of that data. Package-relative loading keeps rule selection independent of the process working directory and workspace contents.

Validate and compile the trusted catalog once per runtime before it handles text writes. Evaluate all rules on the original text and redact the union of detected spans, with deterministic catalog priority for the placeholder kind where matches overlap. Emit fixed markers such as `[REDACTED:password]`, and report the unique kinds detected in lexical order. Skip captures that already consist of a recognized placeholder so retries with sanitized text stay stable. Placeholders carry only a kind. Credential-specific fragments, lengths or hashes would leak information and make equivalent sanitized writes compare differently.

Use patterns with predictable cost on long or malformed input, including unterminated multiline blocks. Cover those cases with synthetic fixtures. Surface a sanitized initialization or write error if the catalog is unavailable, invalid, or fails to process a write. Never fall back to storing the supplied text.

### Return a per-write notice

Keep store return types focused on persistence. At the service boundary, carry the stored record and detected kinds in the write outcome, retaining the existing created flag for adds. Update the internal callers of `MemoryService.update` to consume that outcome. Generate tool notices from validated kind identifiers and keep the record inside the existing escaped memory block. Keep the add duplicate signal available to the lifecycle save pass.

Declare `Memory-Redacted-Kinds` on the `200` and `201` responses of both v2 create operations and on the `200` response of v2 PATCH. Expose it through the existing CORS configuration when applicable. A response header preserves the strict `MemoryEntry` JSON representation shared with reads, and existing clients can continue to consume the stored text directly. The notice is request-local, so even a duplicate of a previously sanitized record reports only kinds found in the new attempt. No request fields or capability identifier are needed.

Keep error messages and memory write diagnostics independent of raw text and matcher captures. Check both client and native tool execution and the lifecycle save error path for exception details that could expose raw input. Preserve the existing transcript and tool-call event contract. Redaction here covers memory write output and diagnostics, while transcripts and other independently recorded inputs follow their existing policies.

## Risks / Trade-offs

- Different submitted credentials can become identical text in one scope. The existing duplicate transaction deterministically reuses the matching entry and the current caller still receives its own redaction notice.
- Pattern rules can miss unfamiliar formats or mask non-secret lookalikes. Test synthetic positives and nearby negatives for each rule family and preserve surrounding text.
- A historical entry can still contain a secret. Replacing its text uses the new policy. Historical reads and metadata-only edits retain stored text, as historical cleanup is outside this change.

## Migration Plan

Deploy the bundled catalog with the harness and v2 response-header contract. The memory database requires no schema migration or backfill. A rollback can reuse the same database, where already stored placeholders remain ordinary text.
