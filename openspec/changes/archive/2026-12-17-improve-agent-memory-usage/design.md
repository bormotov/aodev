# Design

## Context

MemoryService already supports ordered list pages. The turn loop and lifecycle pass share a session-bound registry, but today a selection key also names exactly one callable tool. The SQLite session store holds roles and agents separately from the memory database. The digest renderer and activity excerpt builder both assume ASCII. See proposal.md for the operational impact.

## Goals / Non-Goals

**Goals**

- Give models a bounded way to discover stored knowledge when they lack a useful query.
- Make the source of each new entry verifiable using evidence available when it was written.
- Retain useful multilingual context under existing budgets.

**Non-goals**

Keep the current relevant/all semantics, independent digest access, built-in documentation audiences, save triggers, timeouts, numeric limits on existing operations, system prompt and UI layout. Defer access_scope enforcement, new panels, last-editor history and retrieval by embeddings. The default-on switch is the only change to save policy.

## Decisions

### Resolve permissions before constructing tools

Separate four settings keys from six callable names. Resolve defaults, role and agent overrides once, then expand read into list, search and read at the shared registry boundary. Use this result for advertisement and dispatch in both execution modes and lifecycle passes. A separate list switch would recreate the split users want to remove. Preserve existing availability gates and the add-or-update prerequisite for a save pass. Do not use read permission as a gate on the digest.

The v1 additive rule requires a versioned surface for removing accepted choices. Follow the existing Memory cutover for Agent and Role POST collection and PATCH item operations only. Publish the discovery flag and retire their v1 equivalents together. Use the same canonical keys for settings catalogs, plans, defaults and existing editors. Keep the v1 resource URLs for reads and Location. Avoid translation aliases that would make two settings appear independent.

### Migrate using the old effective settings

Snapshot the old defaults, roles and agents before modifying parents. For roles, then agents, compute old effective read OR search. If either was pinned, pin that result even if equal to the new parent. Otherwise inherit. For pre-role ordered arrays collapse either occurrence to read at the earliest position, remove duplicates and apply the existing difference migration. Preserve explicit empty selections. Include archived records and avoid rewriting unrelated overrides. Reject stale pending plans containing obsolete keys before applying any changes.

### Keep browsing bounded and useful

Call MemoryService.list with the resolved session context. Validate integers separately from strings and booleans. Forward the opaque cursor and use the returned continuation. Show the first 160 Unicode code points of each note with a truncation flag, then encode the entire preview as untrusted data. This bounds text volume without fetching full records into model context. A widened result may fall outside direct-read eligibility. Explain this in tool descriptions. Keep search for keywords and built-in documentation. Teach the two Skills to choose a specific operation and skip redundant writes. Ordinary turns retain on-demand Skill loading.

### Capture creation evidence at the write boundary

Extend the trusted write context and MemorySource with nullable fields. Populate method from the entry point. Carry the originating turn through ordinary and automatic writes when known. Use the backend and reported model of the generating request at invocation time, falling back to its requested model. Native calls may precede completion metadata. Leave unavailable fields null, including for manual HTTP writes without inference. Do not query current agent settings later. Preserve the first source on deduplication, update and deletion. Use nullable columns in the memory database so historical records require no fabricated backfill. Keep client metadata independent.

### Preserve UTF-8 and measure final payloads

Audit explicit and implicit ASCII JSON serialization across Python product code and repository devtools. Emit UTF-8, retain delimiter and control escaping, and update byte consumers including hashes and file writes. Preserve deterministic key ordering. Recheck configuration review digests, branch boundaries and recovery checks with non-ASCII data. Invalidate stale comparisons safely. Keep protocol tokens that require ASCII separate from JSON text.

Measure the actual UTF-8 block including framing. Walk ordered pages until no minimum entry can fit or the cursor ends. Skip oversized records and report exactly the accepted IDs in the internal recall event. Bound working memory to a page and the selected entries. Size lifecycle excerpts after escaping, trimming only at character boundaries. A larger fixed budget alone would leave the oversized-first-entry failure intact.

## Risks / Trade-offs

- Combined permissions expand formerly partial grants → document the mapping, including all-mode discovery, and test explicit double denials.
- More inference and durable writes → preserve opt-outs, bounded work, no-new-activity skips and isolation of failures. Measure an eligible pass and a disabled pass.
- Many oversized records increase scan time → stop when the minimum size cannot fit and test continuation and termination with several pages.
- New source fields consume digest bytes → exercise exact-fit tests with full provenance.
- Older clients cannot submit settings → release generated client, CLI consumers and server together.

## Migration Plan

1. Publish the versioned contract and conformance fixtures. Back up the session and memory databases at a common idle point.
2. Apply each database's versioned migration atomically. Record completion separately so restart after one successful migration is safe. Verify the combined settings and nullable sources before serving traffic.
3. Deploy matching clients, refresh the packaged documentation and verify one explicit and one automatic write across restart.
4. For rollback, stop writers, retain a copy of post-upgrade data, restore both pre-upgrade backups and deploy the previous server and client. The OR mapping loses the original split, so a reverse mapping cannot recover it. Reconcile later writes separately.
