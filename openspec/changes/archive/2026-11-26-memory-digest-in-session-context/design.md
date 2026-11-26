# Design

## Context

`AgentLoop.run` resolves memory context from the stored session and user message, then runs a full-text search before generation. Both CLI composition and the HTTP turn runner reach that loop. The existing prompt builder renders recalled records on each client-mode model call. SQLite's relevant list already filters active records by scope and orders them by update time and ID.

## Goals / Non-Goals

- **Goals** Share digest generation across CLI and server, capture one value per turn, and keep serialized memory within a backend-independent budget.
- **Non-goals** Search-based prompt retrieval, changes to explicit memory operations, a new memory schema, or settings UI work.

## Decisions

- **Read the relevant list once.** Use the existing context resolution and asynchronous list contract with deletion filtering enabled by default. Request a single page with a candidate limit derived from the byte budget and a lower bound on the encoded size of one entry. Every included entry takes at least that many bytes, so later pages cannot extend the prefix. An empty text search has separate full-text semantics. Fetching pages throughout the turn would also expose mid-turn writes. The former automatic all-memory mode applies only to the replaced recall path. Explicit tools and API operations retain their existing mode controls.
- **Budget the rendered message.** Count UTF-8 bytes after the shared renderer applies the trusted instruction, JSON serialization, and escaping. Keep complete entries in order. Taking a prefix makes results deterministic at the limit and preserves provenance and delimiters. Provider token counts would make the effective limit depend on the selected backend. Truncating raw text before escaping could still exceed the configured budget. Reuse the same serialization and escaping primitives for tools and the digest.
- **Capture the digest before inference.** Pass the captured block to the existing prompt builder, which places a `MemoryPromptMessage` between the agent and Skill instructions and the transcript. Preserve the memory message subtype used by the Apple adapter to handle its turn preamble. Client follow-up requests reuse the captured block, and native backends receive it in the initial prompt through the same assembly path. A new turn refreshes it. An SSE reconnect only replays retained events.
- **Use the existing recall event and failure path.** A successful enabled read, including an empty result, emits the same metadata-only `memory.recalled` event with the existing memory author. Preserve cancellation and recall failure classification and attribution. Zero bypasses the read and its event. The stub's list operation yields a deterministic empty page, so ephemeral and conformance runs have no synthetic digest. The conformance recall event still carries its stable stub identity.
- **Use the existing startup configuration pipeline.** Register `memory.digest_budget_bytes` with a default of 2048, standard environment precedence, effective source reporting, and managed PATCH support. Share the effective value between CLI and HTTP wiring. Retain the existing restart semantics for managed edits.

## Risks / Trade-offs

- A very large recent entry can leave the block empty. Keeping the prefix intact preserves recency order and avoids presenting partial records. Explicit memory tools can still retrieve specific entries.
- The byte budget bounds the rendered message. Provider token usage depends on its tokenizer.
- Facts previously found only by matching terms may fall outside the digest. Explicit search remains available when enabled.

## Migration Plan

Deploy with the existing memory database. On startup the default applies to existing sessions on their next turn. Operators can stage zero and restart to disable automatic digest recall. Before reverting to older code, remove the new setting and environment override. Older code will resume its search-based recall behavior.
