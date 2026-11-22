# Proposal

## Why

The API supports reusable agents, but New chat still asks users to configure each session. Managing agents once and selecting them by name makes it easier to start conversations with a consistent configuration.

## What Changes

- Add an Agents screen to list, create, edit, and archive agents.
- Start new chats by selecting an active agent. The WebUI submits the agent ID through the existing session creation API.
- Identify the configured agent in the conversation header and Details while presenting the configuration captured for that session.

## Non-goals

Skills, roles, project filtering, agent import and export, avatars, and colors are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains agent management, session creation by agent reference, and conversation agent identity.
- `webui-shell` gains Agents navigation and updates the new-chat landing behavior to remember an agent.

## Impact

The change affects WebUI routes, navigation, session screens, and browser fixtures. It uses the existing `agents` capability and generated v1 types. Servers without that capability continue to support existing conversations and display an unavailable state for agent management and new-chat creation.
