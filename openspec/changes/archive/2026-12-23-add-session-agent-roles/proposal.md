# Proposal

## Why

A user who needs extra abilities for one conversation currently has to edit a shared agent or duplicate it. Assigning roles to the agent in that chat keeps the choice local and leaves room for future chats with several participants.

## What Changes

- Let the user select multiple active global roles when creating a session. Start with none. Keep these assignments out of agent tools, change plans and subsequent session edits.
- Store role IDs alongside the agent reference. Resolve current memberships and role contents for each new turn, count each role once and report unavailable references without applying them.
- Add Skills and integrations without removing existing abilities. Tell the model which instructions come from session roles and that they take precedence over conflicting agent-role instructions.
- Accept optional role IDs on session creation, reject unknown roles and return agent and session assignments separately.
- Add **Agent role in this chat** to New chat. Show inherited roles read-only, offer other active roles for multiple selection and remove newly inherited selections when the agent changes.

## Capabilities

### New Capabilities

- `session-roles` covers user assignment, additive grants, role identity and unavailable references.

### Modified Capabilities

- `session-storage` persists session role references separately from agent configuration.
- `http-api-contract` defines session creation, validation and role reporting.
- `agent-loop` captures effective Skills and integrations and communicates instruction precedence.
- `webui` handles role selection in New chat.

## Impact

Changes span OpenAPI, HTTP conformance, Python core, both session stores, server turn assembly, generated WebUI types, New chat and user documentation. Existing clients and sessions retain current behavior when no roles are selected. No new dependencies are expected.

Editing session assignments, multi-agent chats, semantic conflict detection and user-defined override or restriction rules are out of scope.
