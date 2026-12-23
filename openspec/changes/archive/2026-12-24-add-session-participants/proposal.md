# Proposal

## Why

A chat currently derives its participant list from the configured agent and recorded authors, including tools. Recording actual membership and the participant behind each contribution now limits the amount of ambiguous history future group chats will inherit.

## What Changes

- Create one stable user membership and one stable agent membership per session. The latter references the stored agent and owns the chat's selected roles.
- Record the responsible participant on new messages and events, including the invoking agent on tool calls and results. Preserve the actual producer separately. Leave system, automated and cross-session input unassigned.
- Migrate existing sessions and ordered role references. Attribute history only where evidence identifies the participant.
- Add `session_participants` and optional `participant_id` response fields. Keep the existing derived `participants` list, author identities, role fields and requests compatible.

## Capabilities

### New Capabilities

- `session-participants` defines fixed membership, contribution attribution and context equivalence.

### Modified Capabilities

- `session-roles` assigns chat-specific roles to the agent membership.
- `session-storage` persists memberships, role ownership and attribution and upgrades existing history.
- `http-api-contract` exposes membership and attribution in session, transcript and event responses.

## Impact

Affects Python core, both session stores, SQLite migration and recovery, CLI and HTTP creation, turn and session event producers, OpenAPI, conformance and generated clients. No new dependencies. Model input, turn handling, permissions and visible UI stay unchanged. Membership editing, multiple users or agents, and separate participant context or execution state are out of scope.
