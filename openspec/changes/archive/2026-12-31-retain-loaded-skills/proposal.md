# Proposal

## Why

An agent can load a planning Skill, pause before finishing the plan and lose the instruction to stop when the user says “continue”. Today each subsequent turn receives a placeholder even when the same participant still has access to the same Skill.

## What Changes

- Keep the catalog lightweight. Only successful built-in load_skill calls activate instructions for that session participant.
- Include each loaded and still eligible Skill's current body once across turns, retries, restart and repeated compaction. Refresh edits at the next turn and omit unavailable Skills.
- Preserve the resolved identity privately alongside the successful call result. Keep original tool transcripts, branch boundaries and participant isolation intact.
- Include retained instructions in prompt accounting without relying on compaction summaries or writing them to memory.
- Keep board Run selection an ordinary request. This change adds no forced loads, workflow enforcement, tool grants, UI, upstream Skill modifications or new public API fields.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agent-loop` — distinguish available Skills from successfully loaded ones in participant-specific prompt assembly and accounting.
- `chat-commands` — preserve loaded instructions across explicit compaction and measure the actual context reduction.
- `project-kanban-board` — clarify that ordinary retention follows an actual load independently of the Skill requested by Run.

## Impact

Python core, runtime and CLI resolution, session stores and SQLite upgrade, compaction and provider-request tests, session and migration documentation. No external dependency, HTTP contract change, memory schema change or WebUI work.
