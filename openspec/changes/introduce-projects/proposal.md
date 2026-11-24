# Proposal

## Why

Work inside a workspace is naturally grouped into projects, often Git repositories. The Skill resolver already understands project locality, but sessions have no durable project association to tell it which project applies.

## What Changes

- Add a durable Project with an opaque ID, a parent workspace, a name, and an optional directory. A project can group sessions without supplying any disk Skills.
- Let a session reference one project or have no project. Use the stored association to resolve the Skill context for each turn.
- Discover project Skills using the existing OpenCode layouts and precedence. Among eligible definitions selected by attachments, prefer project, workspace, then global.
- Allow a workspace-bound agent to attach Skills from its workspace and its projects, alongside global Skills. Global agents can attach across workspaces. A project Skill is effective only in sessions of that project.
- Keep project-based filtering and ranking, agent-to-project bindings, project Skill installation, and HTTP API and WebUI changes out of scope.

## Capabilities

### New Capabilities

- `projects` defines durable project identity, workspace ownership, and optional session membership.

### Modified Capabilities

- `skill-context` derives the active project from the session's stored association and defines fallback for a project without an eligible directory.
- `skills` includes stored project directories in startup discovery so the existing attachment visibility rules can apply to them.

## Impact

The Python domain and session stores gain project records and session references. The CLI and server turn paths build Skill context from stored sessions, and the regular server includes stored project directories in its startup Skill catalog. Existing agent scope, Skill reference formats, and HTTP and WebUI surfaces are reused.
