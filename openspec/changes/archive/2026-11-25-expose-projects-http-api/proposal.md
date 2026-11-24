# Proposal

## Why

Projects already group sessions and provide project-local Skills in the Python implementation. HTTP clients need a shared contract to manage those projects, start and find project sessions, and discover the Skills available in context.

## What Changes

- Add authenticated project create, read, list, update, and delete operations within a workspace. A project has a stable ID, a workspace-unique name, and an optional workspace-relative directory.
- Accept an optional project ID in both session creation modes. Return the stored project ID in session responses and support filtering the session list by project.
- Add a read-only Skill catalog that lists global, workspace, and project definitions with their origin and scope label. Clients can select a project, an agent, or both.
- Document capability discovery, strict input schemas, and standard Problem responses for invalid directories, duplicate names, and projects that still have sessions.
- Keep memory filtering, project Skill installation, and UI changes out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `http-api-contract` defines project operations, optional session membership, and contextual Skill discovery.
- `api-conformance` adds capability-gated HTTP coverage for projects, project sessions, and contextual Skill listings.

## Impact

The shared OpenAPI contract, JSON Schemas, and generated API bindings gain additive fields and operations. The Python server and both session stores implement the contract using existing project IDs, session relationships, and Skill discovery. The future Rust implementation can adopt the same contract independently.
