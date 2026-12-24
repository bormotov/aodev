# Proposal

## Why

The loop treats every assistant turn in history as the acting agent's work. A shared log needs a consistent way to show each agent what it said, what it did and what it heard from others.

## What Changes

- Make `view(log, participant)` the sole read-only conversion of session history into model context for generation, compaction and context accounting.
- Keep the acting participant's own turns and linked tool exchanges. Present other participants' visible text as incoming input, labeling each contribution when multiple other authors speak.
- Exclude other agents' private work and preserve existing system and cross-session representations. Keep role order and tool linkage valid for providers.
- Preserve existing one-user, one-agent requests and prompt cache behavior exactly.

## Capabilities

### New Capabilities

- `participant-context-view` defines visibility, attribution, ordering and tool pairing for a participant reading a log.

### Modified Capabilities

- `agent-loop` uses the acting participant's view for every history-based request and its accounting.
- `chat-commands` uses the same view to summarize and measure active context during explicit compaction.

## Impact

Python core prompt assembly and compaction change. Core and inference mapping tests will compare two views of one synthetic log and guard existing requests. Session membership stays fixed. No HTTP, storage, UI or dependency changes. Multi-agent chats, turn handling, phase rules, anonymization and per-participant compaction state remain out of scope.
