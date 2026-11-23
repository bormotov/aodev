# Proposal

## Why

Reusable instructions are currently copied into system prompts or kept as repository files, making them hard to reuse and update across agents. A persistent Skill entity lets agents capture reusable guidance as data while keeping large instruction bodies out of the initial prompt.

## What Changes

- Add a persistent Skill with a name, an apply description, Markdown body, and optional reserved project label.
- Allow an agent to reference multiple skills and a skill to be attached to multiple agents.
- Include each attached skill's name and description in prompt assembly, with the body available on demand through an implementation-defined loading mechanism.
- Capture attached skills in the immutable configuration snapshot stored with a session.

## Capabilities

### New Capabilities
- `skills`: Persistent skill data and its use as reusable instructions.

### Modified Capabilities
- `agents`: Agents can attach skills.
- `agent-loop`: Prompt assembly introduces attached skill summaries and on-demand body loading.
- `session-storage`: Session snapshots preserve the skills attached at creation.

## Impact

Affected areas are the `aodev-core` domain and prompt assembly, the Python session store and SQLite migrations, and focused core/store tests. This change does not alter the HTTP API or WebUI and adds no script or tool payloads to skills.
