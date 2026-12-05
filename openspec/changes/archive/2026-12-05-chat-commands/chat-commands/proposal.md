# Proposal

## Why

Users need short, repeatable ways to act on a session. Workspace and project owners also need a way to share reusable prompts through the harness.

## What Changes

- Add session-scoped command discovery and invocation in the harness. Plain-text callers that use the command-aware input path can invoke a command with a leading slash or escape the slash for ordinary agent input. An unknown command returns a clear error.
- Add Markdown prompt templates with OpenCode-style argument substitution. Resolve template names from the project, workspace, global, and built-in layers in that order. Report the winning origin and apply the same directory trust policy as disk Skills.
- Add three model-free system actions. `compact` reduces the context used by later turns and saves the compacted result through the existing memory rules, coordinating with lifecycle saves. `search` returns results from existing searchable data, starting with memory. `help` lists the effective commands.
- Persist system-action outcomes as structured session history events so future client changes can display them.

## Capabilities

### New Capabilities

- `chat-commands` covers command discovery, dispatch, template expansion, and the initial system actions.

### Modified Capabilities

- `agent-loop` uses durable compacted context when assembling a later turn's prompt.
- `memory` coordinates explicit compaction with lifecycle memory saving.
- `session-storage` persists command outcomes and the compaction boundary.

## Impact

The Python harness, prompt assembly, session storage, memory lifecycle coordination, and disk discovery are affected. API and UI integration, including CLI presentation, belongs to separate changes. Skill invocation prefixes, commands shipped by Skills or integrations, argument schemas, additional memory actions, and shell substitution are outside this change.
