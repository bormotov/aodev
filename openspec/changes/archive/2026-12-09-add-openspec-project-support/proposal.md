# Proposal

## Why

Projects that manage their changes with OpenSpec keep everything in files and reach the tool through an agent. Which changes are in flight, what their artifacts and tasks look like, what is archived and what can be done next stay invisible unless someone reads the repository. A session panel tab that reads a project's OpenSpec state, shows the process and starts the next step in the current session makes that work visible where the conversation happens.

## What Changes

- Add optional OpenSpec support per project, disabled by default. Enabling it requires the project's directory and an `openspec` directory inside it, and verifies the installed OpenSpec CLI against a supported version range. A failed check leaves the project disabled and reports what the CLI returned and which versions are supported.
- Advertise an `openspec` capability and expose authenticated project-scoped reads: the project's OpenSpec state with its active changes and available actions, a change with its artifacts, tasks, delta specs and metadata, artifact contents, and the archive.
- Record a durable `openspec.updated` event for the project whenever the server observes that its OpenSpec data changed, and deliver it to every session of the project through the session event stream.
- Add an OpenSpec tab to the session panel for sessions of an enabled project. It lists the changes in flight, opens a change with its task checklist and artifacts, browses the archive, offers a session-scoped link to a change, and starts OpenSpec actions as turns in the current session.
- Leave the agent side unchanged: no tools, prompts or Skills are added, and turns reach OpenSpec only through the project's existing command templates.

## Capabilities

### New Capabilities

- `openspec`: project-scoped OpenSpec support — opt-in and CLI compatibility, reads of changes, tasks, artifacts and the archive, change events, and the session panel tab with its actions.

### Modified Capabilities

- `session-storage`: the OpenSpec opt-in flag and OpenSpec change events are durable in both stores.
- `api-conformance`: the suite covers OpenSpec reads, enabling outcomes and change events.

## Impact

Extends the v1 contract (`api/openapi.yaml`, the `project`, `info` and `session_event` schemas, and new problem codes), core protocols, both session stores with a new schema version and its backup and rollback notes, the server with the first process launch from a request path — a bounded CLI version probe — and the turn runner's event observation, and the WebUI panel registry, session route and a new `openspec` feature. The board and other panel tabs are unchanged. No new dependencies: the YAML parser and the Markdown renderer already exist.
