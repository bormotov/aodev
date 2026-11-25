# Proposal

## Why

Agents created through the public API are available everywhere, even when they are intended for one workspace. An explicit scope lets the Agents screen and New chat show the agents available in the current workspace and gives future resource restrictions a scope to build on.

## What Changes

- Agents are global or bound to one workspace. A workspace sees its own agents and global agents. Without a workspace, only global agents are listed and selectable.
- Existing global agents stay global. New agents default to global unless the user chooses Workspace in Agent settings.
- The Agent API exposes scope on reads and accepts it on create and edit. New session creation enforces the same eligibility rule as the agent list.
- Project binding, new scope-based resource filtering, and migration or rebinding of existing chats are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agents` covers workspace eligibility for agent listing and new session selection using the existing durable binding.
- `http-api-contract` exposes agent scope and the active workspace, validates scope writes, and documents scoped listing and session creation.
- `webui` adds the scope control to Agent settings and applies workspace context to Agents and New chat.
- `api-conformance` covers scope round-tripping and eligibility through the HTTP API.

## Impact

The change affects OpenAPI and generated models, the Python server and both stores, and the Agents and New chat views. Existing session references and transcripts remain intact.
