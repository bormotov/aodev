# Design

## Context

In `turnReducer.ts`, each draft step stores one text string and one reasoning string. Even after `model.responded`, the draft path reconstructs those strings by filtering the authoritative content by type. In `Chat.tsx`, the stored path reads that content in order. The paths reuse individual disclosure and Markdown components, but place calls, results, and generation details in different containers or positions. The `article + article` rule in `style.css` makes a gap depend on those containers.

## Goals / Non-Goals

**Goals**

- Use one presentation for equivalent message boundaries, prose runs, and activity rows across deltas, acknowledged messages, and history.
- Use existing message IDs, tool call IDs, and author-and-step identity to reconcile at the current turn lifecycle boundaries.

**Non-Goals**

- Changes to the SSE or HTTP contract, persistence format, or Markdown policy.

## Decisions

### Preserve ordered parts as the draft grows

Accumulate typed runs in arrival order within the matching draft step. Use the same content-to-block conversion for ordered draft parts and stored message parts. Concatenate contiguous assistant text exactly, leaving paragraph parsing to the existing safe `MarkdownText` component. Normalize fragments of a contiguous reasoning run into one Thinking row with its literal text. Start a new run at a typed boundary and a new message group at a message or step boundary. An empty display block, such as whitespace-only reasoning, can still separate two text runs.

At `model.responded`, use the supplied message content and metadata directly for that step. The embedded content can reveal boundaries and activity that the preceding deltas did not carry. Keep event-level author handling, the older v1 fallback, and replay deduplication. Deriving ordering from the existing two strings would require reconstructing information already discarded.

### Share message layout and reconcile known identities

Map draft steps, embedded assistant messages, and stored messages to a shared transcript presentation with the same author heading, message wrappers, prose blocks, and activity rows. A call disclosed by an embedded assistant message can occupy its saved position immediately. Reconcile later `tool.called` events by call ID and reuse their existing rendering for legacy streams that lack the embedded call. Keep a tool result at its own arrival position and use the embedded tool message ID when available to reconcile it against history. Keep call linkage independent of row adjacency. Preserve the existing question-card placement and disclosure controls.

Keep the existing terminal refresh. When history arrives while the draft still exists, select the persisted representation of a known message or call in the same render pass. Suppress the matching draft entry and retain unmatched live content while the turn is active. Group consecutive entries by author without merging their message boundaries. This addresses both ordinary completion and the overlap seen during replay or a mid-turn refresh.

### Make spacing depend on transcript structure

Apply gaps and indentation to the shared message and block structure. Preserve Markdown's internal paragraph spacing, the user background band, and the prose measure. Sharing CSS tokens alone would leave spacing dependent on the two different DOM structures.

## Risks / Trade-offs

- Some boundaries first become visible in an authoritative message → render the structure as each event makes it available and compare equivalent snapshots in the acceptance test.
- Reconciliation may expose the same call in the embedded message, a later event, and fetched history → assert single rows and chronological associations, including resumed turns and the existing question-card cases.
- An existing browser test distinguishes live and stored views by their container hierarchy → synchronize on delivery of the terminal event and completion of the history refresh, and measure relative block geometry at a fixed width.

## Migration Plan

Ship through the normal WebUI build. Roll back by deploying the previous WebUI build. Both builds read the existing stored messages.
