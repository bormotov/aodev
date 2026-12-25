# Design

## Context

Both HTTP send paths accept strict bodies. The runner picks the first actor before queuing peers. Both stores currently save that queue's recipient set as the next default. The participant view hides same-question peer answers and conditionally labels incoming authors. The WebUI restores recipient_ids from Session.

## Goals / Non-Goals

Keep a single authoritative routing decision across HTTP, execution, history and model input. Preserve independent answers and prompt prefix reuse. Exclude private conversations, changes to authorization, recursive dispatch and notifications outside chat.

## Decisions

### Negotiate additions within v1

Advertise group-chat-mentions and add optional group_mentions only to both ordinary send bodies. New multi-member groups require mentionable names. Session mentions_enabled is derived from roster eligibility, including compatible legacy groups; single-agent and incompatible legacy sessions report false. Apply group instructions to every group and describe mention syntax only for eligible rosters. Apply assistant attention automatically in eligible groups. See http-api-contract for wire details.

### Resolve before choosing an actor

Use one core resolver from both ordinary input paths before turn_runner selects an agent. Validate supplied IDs even when overridden. Scan each text part using the mentions grammar, including punctuation boundaries and literal text inside Markdown. Map folded names to local membership IDs, then filter the ordered roster. Keep the raw text. Never run dispatch on output, commands, system deliveries or structured answers.

Pass effective recipients and a separate decision to update the default through group admission. In memory and SQLite, commit message addressing, first turn and queue atomically. Skip the selected_participant_ids_json update on overrides. Persist addressing and parsing mode on the message so cancellation and queue cleanup cannot erase them. Derive attention from committed visible assistant text, including retained partials. Old messages lacking provenance stay unhighlighted. Use reliable historical turn links for old audiences only when complete.

### Separate stable instructions from varying audiences

Snapshot ordered names and active role labels from agent and session assignments at creation or upgrade. Store descriptive labels only, encode them as data and never copy peer prompts, role instructions or grants. Resolve live permissions as today. Build a deterministic per-reader block in the system prompt before varying content in the core loop. Reuse it on continuations and in context budgeting. A changing list of current targets in that block would invalidate the prefix.

Project audiences alongside messages in participant_context after same-input filtering. For example, B sees “To A” on a prior request and “A to user” on the visible response. Keep existing conditional author labels separate. Carry audiences through compaction and preserve tool batches. Never infer an old target from the latest selection.

### Keep the client advisory

Use generated types in Chat.tsx. Filter completion at the caret and highlight text nodes without injecting HTML. Test the client against the same examples as the HTTP grammar. Recompute provisional highlights from accumulated streaming text and reconcile with final message metadata. Keep draft selection local across overrides and restore the server default on reopen.

## Risks / Trade-offs

- Typos may send to the selected group. Highlight only known mentions and keep selection visible.
- Role labels may age. Describe them as initial roles and enforce live grants independently.
- Unicode case folding can differ across runtimes. Include multilingual and expanding folds in parity tests and treat server routing as authoritative.

## Migration Plan

Ship contract and conformance coverage first. Use a verified versioned backup and transactional SQLite migration for roster snapshots and optional message metadata. Preserve all existing text, membership IDs, queues and defaults. Leave incompatible rosters untouched. Deploy server before WebUI. To roll back, disable new client requests first, drain pending turns and retain stored metadata. Restore the verified backup only if an older server requires the prior schema, accounting for intervening writes.
