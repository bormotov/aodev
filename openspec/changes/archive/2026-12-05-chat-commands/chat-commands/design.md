# Design

## Context

The core agent loop loads stored messages and assembles each prompt from agent instructions, the memory digest, and history. It has no compaction checkpoint. The server's `TurnRunner` and the CLI also have separate input adapters. Session storage enforces one active HTTP turn per session, including suspended turns. The regular runtime runs a separate memory save pass after successful activity. Its persistent watermark records what activity was offered, even when the pass wrote nothing. Memory and session data use separate databases. Disk Skill discovery already resolves live workspace and project roots and applies a shared trust constant.

## Goals / Non-Goals

**Goals.** Provide one reusable harness entry point for command-aware text and structured invocation, one effective catalog for both, and durable command outcomes. Keep compaction independent of the model, preserve the transcript, and coordinate the save with the existing lifecycle.

**Non-Goals.** HTTP routes, request and response schemas, SSE projection, CLI or WebUI presentation, agent-specific command attachments, and Skill or integration command packages belong to follow-up work.

## Decisions

### Dispatch before ordinary turn creation

Use a session input service alongside the current turn orchestration. Resolve and authorize the session and its current agent once for a submission. Both the text adapter and future structured callers dispatch with that same context. Route ordinary or escaped text through the existing turn path. Send a template's expanded text through that path once as a user message. This preserves the selected agent, Skill and tool resolution, and ordinary persistence semantics. Built-in actions return typed harness results without resolving a model backend. Keep the existing transport entry points on their current path until the API or UI follow-ups adopt the service. Parsing inside the agent loop would mix command errors and model execution and would offer no reusable catalog or structured entry point.

### Reuse session directory resolution

Derive workspace and project from the same resolved context as Skills. Check the same trust constant for every file layer, including global and built-in. Use `.opencode/commands/` under workspace and project roots, the effective data directory's `.opencode/commands/` for global templates, and `commands/` under each configured built-in root. Within a source root, accept OpenCode's legacy singular command directory with the plural directory taking priority. Honor built-in root order and keep the first valid definition across ordered built-in roots. A missing root contributes no entries. Resolve the catalog live and retain the selected definition for the invocation.

Reuse Markdown frontmatter parsing and existing containment conventions. Accept the filename-derived name, optional description and Markdown body. Treat shell blocks and attachment markers as literal text. Ignore frontmatter model and execution controls. This subset supports reusable prompts while the session agent stays in control of ordinary turn execution. [OpenCode command format](https://opencode.ai/docs/commands/)

### Use existing search services and store displayable results

Use the memory service's bounded, all-memory search with session context for ranking and the existing caller authorization for that data. Reject unauthorized access before the provider runs. Pass the query as a string through the existing search implementation. Return source-tagged, bounded display data and record the same outcome in session history. Keep system event reads behind session authorization and apply the originating resource's read permissions to stored search hit payloads when they are read back. Keep command arguments, search hit content, and summaries outside operational logs. Give help the same resolved catalog used to dispatch commands.

### Store an extractive summary and a message boundary

With no inference, deterministically select and shorten user and assistant text from eligible older exchanges. Preserve chronological order and speaker attribution. Use bounded excerpts and an explicit byte budget. Skip tool payloads, hidden reasoning, and command events. Retain a recent suffix at complete turn or exchange boundaries so future prompts cannot contain dangling tool calls. Only publish a compaction when its prompt projection is smaller. For subsequent compactions fold the prior compact summary into the new prompt projection and cover only newly removed activity for memory saving. Redact the summary and render it as delimited, escaped historical data in prompt assembly. Keep original message IDs, message counts, and pagination intact. A model-generated summary or transcript rewrite would change either the command's inference behavior or the user's visible history.

### Coordinate memory writes and publication across databases

A compaction claims a durable operation with its session revision and target message boundary in the session database. Have turn admission and compaction use the same reservation rules, with recovery for an abandoned operation. Record coverage separately from the lifecycle claim watermark. Track the actual offered range for a lifecycle write, excluding activity omitted by range and rendering limits. A pass without a successful save produces no coverage. Use a shared durable reservation for overlapping activity across runtimes. An in-flight lifecycle pass settles under its existing bound before compaction determines which ranges still need a write. Check the reservation at write time so a timed-out worker cannot commit after another operation takes over.

Use the shared memory service for uncovered activity and durable operation receipts in the memory store so the write and its receipt commit together. Record lifecycle coverage from successful saves using the same receipt mechanism. When retrying publication, reuse matching receipts and recheck the session revision. Commit the summary, boundary and success event together in the session database. This sequence covers a crash after the memory write, before session publication, and avoids relying on text deduplication alone to infer that differently worded saves cover the same activity. When a receipt is present, future lifecycle passes skip covered activity and can offer later or otherwise uncovered activity under their normal policy.

## Risks / Trade-offs

- Extractive summaries can omit useful context. Keep recent exchanges verbatim in the prompt and retain the full transcript for inspection.
- Coverage describes which activity a save processed successfully and cannot measure which facts it retained. The active prompt summary is built independently from the transcript.
- Search results in durable events carry the sensitivity of the original records. Bound the payload and scope access to both session and source permissions.

## Migration Plan

Use ordered, additive migrations for command history, compaction state, and save receipts, with the existing backup conventions for both databases. Existing sessions start with full active history and no recorded successful coverage. Keep the older lifecycle offer watermark for ordinary retries. Restore compatible, verified session and memory backups together when rolling back across the migrations. That restore discards subsequent writes.
