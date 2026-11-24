# Proposal

## Why

The API supports workspace projects and session membership, but users currently need an API client to manage projects or start a session in one. The WebUI should also identify the project that supplies a Skill so users can distinguish definitions with the same name.

## What Changes

- Add a Projects page where users can list, create, edit, and delete projects in the active workspace. A project has a name and an optional workspace-relative directory.
- Add an optional project choice to New chat, show the project name in the conversation header, and let users filter the session list by project while keeping its date groups.
- Show Skill origin in the Skills browser. Display the project name for Skills supplied by registered projects and offer those Skills with their project scope in Agent settings.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` adds workspace project management, project-aware sessions, and project Skill visibility.
- `webui-shell` adds the Projects route and navigation, and a server-backed project filter for the session sidebar.

## Impact

The WebUI uses the existing project CRUD, session, and contextual Skill catalog operations through the generated HTTP client. Coverage extends to routing, project forms, session creation and filtering, and Skill browser and picker behavior.

## Non-goals

Memory filtering by project, installing Skills into project directories, project-level agent binding, and project templates.
