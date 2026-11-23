# Proposal

## Why

Skills and agent attachments are available over HTTP, but users cannot author or select them in the WebUI. Managing reusable instructions once and attaching them from Agents completes the existing workflow and makes the session's captured instructions inspectable.

## What Changes

- Add a capability-gated Skills screen with paginated listing, creation, editing, and confirmed deletion for name, description, and Markdown body.
- Add skill attachment selection to Agent create/edit forms, preserving selection across pages and failures.
- Show captured skills in conversation Details using the session response.
- Present validation, name conflicts, unknown skills, and deletion conflicts through existing problem feedback.
- Reuse the established safe Markdown rendering, shared controls, and responsive shell.
- Roles, project filtering, file import/export, and advanced Markdown preview are outside scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui`: Skill management, Agent attachment controls, and captured skills in session Details.
- `webui-shell`: Skills navigation and the shared hash route.

## Impact

Implementation affects `web/src/features/skills/`, Agent forms, conversation Details, app routing/navigation, strings, and shared presentation code where reused. Component and browser fixtures and tests will cover the existing HTTP contract, pagination, safe rendering, accessibility, and unsupported servers. UI guidance will record where Skill information belongs.
