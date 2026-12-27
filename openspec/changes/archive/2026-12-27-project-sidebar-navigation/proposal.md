# Proposal

## Why

Project headings currently group conversations but offer little control over a long sidebar. Users also need to file an existing conversation under a project, change its project or take it out without starting over.

## What Changes

- Make projects collapsible sidebar rows with indented session trees, the existing New chat shortcut and a menu linking to current project settings. Keep names inert and the session-first startup unchanged.
- Show the existing board icon as a disabled button only on board-enabled projects. Keep the working conversation header shortcut unchanged.
- Add Move to between Rename and Delete in the sidebar session menu. Offer existing projects and a final No project option.
- Extend v1 session merge patch with capability-gated nullable project membership and use it from the WebUI. Preserve identity and history.
- Defer the project page and full-width board. Exclude drag and drop, inline project creation and changes to the conversation header menu.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell` — project row actions, hierarchy, collapse and filtering.
- `webui` — session destination submenu and recovery after moves.
- `projects` — durable reassignment of one session and project context.
- `http-api-contract` — negotiate membership changes on updateSession.
- `api-conformance` — verify moves and compatibility over HTTP.

## Impact

OpenAPI, conventions, HTTP conformance, Python core, both stores and server, generated descriptions and WebUI client, sidebar, project-dependent views and tests. Reuse the existing nullable session project reference. No new dependency, migration or Rust implementation is planned.
