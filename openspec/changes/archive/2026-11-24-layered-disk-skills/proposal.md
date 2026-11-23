# Proposal

## Why

Skills currently live only in the system store. Teams need to use instructions versioned with a workspace or project directly from disk.

## What Changes

- Discover live, read-only Skills in workspace and project directories using OpenCode's local file conventions. Keep global Skills editable in the system store.
- Support optional project directories and resolve attached Skills by name in the session's context. Project definitions take precedence over workspace definitions, followed by the global store.
- Keep attachments explicit. Global agents can select across all contexts. Workspace-bound agents can select from the global store, their workspace, and its projects.
- Use one effective Skill set for the prompt catalog and `load_skill`. Include the winning origin and description in resolved metadata.
- Log each valid disk Skill candidate found at `INFO`, with one single-line record that includes its full canonical path, opaque ID, normalized name, scope origin, and source layout. Omit descriptions, bodies, and raw frontmatter.
- Use a single permissive directory trust constant for this release.

## Capabilities

### New Capabilities

- `skill-context` covers workspace and project context for Skill discovery and resolution.

### Modified Capabilities

- `skills` gains disk discovery, layered name lookup, and origin metadata.
- `agents` gains workspace visibility and explicit named attachments while preserving managed Skill references.
- `agent-loop` uses one set of contextual Skill definitions for the turn.

## Impact

The change affects Python domain models, durable attachment storage, runtime composition, and the Skill catalog and loader. HTTP and WebUI changes, import and export, disk Skill editing through the UI, override reporting, caching, and other agent settings on disk are separate work.
