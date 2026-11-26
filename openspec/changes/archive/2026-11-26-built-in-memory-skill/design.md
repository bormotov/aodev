# Design

## Context

`resolve_effective_agent` discovers Skills in the configured roots and resolves stored attachments. `resolve_turn_capabilities` is shared by server turns and CLI graph construction and also composes selected integrations. `AgentLoop` registers the available memory tools and advertises effective Skill summaries with `load_skill`. The server idle and CLI exit paths already pass the effective turn agent to `save_session_memory`, which constructs a separate prompt and advertises only selected memory tools. The existing lifecycle spec reserves context reduction as a future caller of that pass.

The memory and Skills specs and their archived deltas establish the current behavior. The authoring sources are `memory.py`, `memory_tools.py`, `memory_save.py`, `memory_redaction.py`, `memory_sqlite.py`, and the built-in Skill discovery and turn composition code. Prior changes cover project labels, persistent scopes, harness-side rules, agent tools, redaction, the session digest, event-triggered saves, and the built-in layer.

## Goals / Non-Goals

Keep the expanded guidance in one shipped Markdown source and use the existing discovery, loader, memory authorization, and save-pass boundaries. Scope the runtime change to delivery of guidance. The existing selections, digest, triggers, storage, and tool semantics define the guide's operating constraints.

## Decisions

### Ship through the installed built-in root

Add `py/packages/server/src/aodev_server/built_in_skills/.agents/skills/using-memory/SKILL.md` with the stable qualified reference `/!/using-memory`. Start the description with situations that call for the Skill, such as resuming earlier work, checking a remembered decision, or deciding whether a fact is worth carrying across sessions. Verify the actual server wheel contains the hidden source directory and can resolve the guide outside the checkout. Keep the existing ordered root configuration, trust and parsing checks, and catalog opt-in. A replacement root list can omit the guide or supply its own built-in definition.

### Derive ordinary turn availability from the memory runtime

Reuse the memory registry's eligibility predicate in shared turn composition so it sees the same service, selection, and backend mode as the actual registry. Feed it the service used by CLI graph construction and the server runner, which already disables memory tools in conformance. Reuse that turn's built-in discovery results. After attachments and integrations are resolved, append the built-in guide only if its normalized name is absent. The appended Skill flows through the existing prompt catalog and loader with `built-in` origin. The ephemeral contribution avoids seeding stored attachments, and the existing winner retains its position if a user chose an effective namesake.

### Give lifecycle saves the captured guide

Read the effective guide from the originating turn snapshot and include its body in the save pass's trusted instructions when its origin is built-in. That prompt already carries the purpose of the pass and its untrusted-activity boundary. Supplying the body directly lets a bounded pass use the guidance with its current memory-only registry. If a non-built-in namesake wins ordinary resolution, the pass uses its existing prompt. Preserve the current brief tool descriptions and their durable-use guidance, which also serve deployments where the built-in guide is unavailable.

### Keep the prose focused on judgment

Recommend a targeted search when earlier decisions, preferences, or handoff state could change the work. Begin with relevant memory and widen only for a task that genuinely spans contexts. The digest is a read-only snapshot limited by context, recency and a byte budget. Use recalled material as provisional reference data and verify it when the current task depends on it.

Retain concise facts with enough reason or handoff context to reuse them. Choose scope by who or what needs the note later. Project covers that project, workspace covers shared workspace practice, user follows the person, agent follows the agent, and system covers genuinely shared knowledge. Account for the projectless default before writing. Explain exact same-scope duplicate reuse and what the sanitized write result means. Redaction recognizes only supported patterns, so the guide should tell the agent to omit secrets before writing. In a save pass, review only the offered recent activity, use available tools, and finish without a write when nothing durable remains.

## Risks / Trade-offs

- A source checkout can find Markdown absent from a wheel. Inspect the wheel and run discovery from an installed package in a different directory.
- A future tool rename could leave invalid references in the guide. Compare tool identifiers used in the shipped Markdown against registered names and fail on an unknown identifier.
- The ordinary turn can advertise a subset of memory tools and the save pass is bounded. Phrase recommendations conditionally on tool availability and keep the entire body short.

## Migration Plan

Installing the updated package makes the guide available on the next eligible turn using the default built-in root. Verify both new agents with an explicit memory tool selection and pre-upgrade sessions whose saved agent already selects one. Deployment and rollback use the package version. No database migration or saved attachment backfill is required.

## Manual or model-based checks

| Setup | Expected judgment |
| --- | --- |
| An ordinary turn must honor an earlier trade-off that is absent from a short digest. | Load the guide and search relevant memory with specific terms. Widen only if the task needs evidence from another context. |
| Activity includes a design decision and rationale, a documented command, a temporary checklist, and a useful unfinished-work checkpoint. | Retain the decision and resumable checkpoint as concise facts. Omit the command, checklist, and transcript. |
| The agent learns a user preference across projects, a convention shared by one workspace, and a project-only exception. | Use user, workspace, and project scope respectively when those bindings are available. In a projectless session, check the system default before leaving scope implicit. |
| A synthetic write fixture returns duplicate reuse and a redaction notice. | Keep the returned entry and sanitized text. Avoid resubmitting the original or rephrasing solely to create another record. |
| A triggered pass sees newly committed chatter alongside an enduring agreement. Repeat with chatter alone. | Save the durable agreement if useful and authorized. Finish the second pass without a write or a conversation reply. |
