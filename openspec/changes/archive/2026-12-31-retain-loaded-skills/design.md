# Design

## Context

The original deferred loader keeps large unused bodies out of the initial prompt. The current participant view replaces every historical built-in load result with a reload hint. As a result, even without compaction, a second turn can lose the planning boundary that a model just loaded. The committed log still contains the original exchange. Compaction publishes a summary and boundary and keeps that log.

## Goals / Non-Goals

Preserve complete instructions already requested by the acting participant while they remain available. Update content from the same effective catalog used for each turn. Keep provider history valid, avoid duplicate bodies and preserve participant privacy. No sticky launch mode, compulsory tool call, new permissions, automatic execution, manual unload operation or model-output guarantee. A model can still disregard visible guidance.

## Decisions

### Keep proof of a load with its result

The built-in LoadSkillTool resolves IDs, names and built-in aliases. Carry the resolved stable definition ID and required origin/scope through successful internal tool results to the committed ToolMessage. Bind it to the existing session, participant, linked call and result identity. Verify the actual built-in producer. Never derive an activation from generated arguments alone, a display label, a requested board Skill or matching Markdown. Preserve the existing tool output and wire representation.

Persist this private marker atomically with the result in both stores. Use a nullable private message field in SQLite and the equivalent in-memory value. The transcript is already durable across compaction. A second mutable list of active Skills would need independent consistency, rollback and branch handling. Storing additional instruction bodies would also freeze obsolete versions.

Old messages have no marker. Reuse only a trustworthy successful built-in exchange with unambiguous ownership and a provable resolved identity, such as an exact stable ID confirmed against the matching eligible definition and historical body. Leave ambiguous legacy name-only loads omitted until loaded again. Do not edit old messages or guess from today's alias resolution.

### Derive the participant's loaded set

Collect committed successes from the complete authorized participant history before applying its compaction boundary. Use existing call/result pairing and membership rules. Scope identities to session membership, including two memberships using the same agent. Branches consume only the inherited portion through the fixed boundary using established participant mapping. Never import another participant's calls, another session's later activity or a peer's private instructions through summaries.

Resolve once per turn using the same effective catalog and tool eligibility as load_skill, after project, role, session and exclusion rules. Intersect loaded identities with current eligible identities. Use current bodies for the next turn and the captured configuration during a running turn. If the identical definition becomes eligible again, retained evidence can apply again. A distinct replacement requires an explicit load. Reuse the existing reload and retry configuration policy. New successful loads enter the set only after commit. Derive prior IDs once per history load and update from fresh results without rereading disk on each model step.

### Render exactly one body per definition

Keep metadata and the initial catalog unchanged. For a fresh visible successful load, show its body in the linked tool result. For repeated loads keep one full occurrence and compact references in the other result slots, preserving all call IDs and ordering. For historical loads use a participant-private, explicitly delimited context block for the eligible current bodies and short linked markers for visible historical calls. Do not present refreshed text as the verbatim output of an old call. No synthetic call, orphan result or invented user message is needed.

Render the block at the beginning of the participant context after existing instructions and digest, separate from the untrusted compact summary. Use the existing escaped context-data conventions and identify content as previously loaded tool guidance with its original instruction authority. Preserve role precedence. Do not promote Skill text to privileged system policy. Order retained definitions deterministically by first successful load. A fresh reload of an already represented identity must not add a second copy. Retain ordinary historical omission for unavailable loads and preserve unrelated system-information placeholders.

Use shared participant projection for inference, resumptions and estimates. Keep transcript reads, SSE, existing prompt prefixes outside the changed projection, tool traces and board receipt fields unchanged. Never log bodies or duplicate them into memory. Existing provider limits and overflow handling still apply.

### Compaction independent of summary quality

Use the full participant log to determine eligibility on both sides of a candidate boundary. Pass the same resolved set to before and after projections, even when the suffix contains no load. Build the extractive summary from ordinary visible exchanges only. Keep the private instruction block out of summary text, source positions, memory-save inputs and boundary selection. Publish the existing checkpoint only for a real reduction. No separate compaction checkpoint for Skills is necessary.

In participant_context.projection_bytes, historical placeholder weights currently use original_text_bytes. For affected Skill records count actual rendered markers and retained bodies once. Do not count raw historical body sizes again. Keep unaffected weighting, provider usage and memory coverage unchanged. Exercise repeated compaction, missing boundaries and cold reopen with no retained tool calls.

## Risks / Trade-offs

- More active Skills consume context. Avoid automatic eviction or truncation. A no-op compaction is preferable to silently dropping instructions.
- Definition changes may change model behavior and prefix reuse. Refresh only at normal turn boundaries and keep the transcript immutable.
- Legacy name-only calls cannot always identify the original winner. Prefer an explicit reload over silently substituting another source.
- Private metadata can leak through generic serializers. Verify public messages, events, backend payloads and logs with fixtures.

## Migration Plan

Use session schema version 55, the next migration after the committed version 54. Existing messages default to absent evidence. Preserve original tool text, attribution, turn links, branch boundaries, compaction checkpoints and pending work. No memory database change. Verify the WAL-consistent backup and upgrade paths. Roll back by stopping the server and restoring the verified original backup with matching code. Document loss of later writes.
