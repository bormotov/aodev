# Proposal

## Why

Asking one participant a question currently changes who answers the next question. Agents also need to know which shared requests belong to them and when to ask the user for a decision.

## What Changes

- Address one or several agents with `@name` or everyone with `@all`. Keep one shared message and preserve the usual selection for the next send. Unknown names remain literal text.
- Require single-token names in new mention-enabled groups. Reserve `user` and `all`. Keep existing groups with incompatible names in legacy mode.
- Give each group agent stable instructions identifying itself, its peers and their roles. Show recipients alongside each request. Agents speak only for themselves and treat peer replies as information without authority.
- Highlight recognized mentions, complete names in the composer and visibly mark replies that ask for user input with `@user`. Agent references never start turns.

## Capabilities

### New Capabilities

- `mentions` defines token recognition, targeting and attention.
- `group-chat-rules` defines automatic instructions and their stability.

### Modified Capabilities

- `multi-agent-chats` defines eligible names and legacy groups.
- `http-api-contract` negotiates mention support and exposes message addressing.
- `turn-selection` scopes overrides to one send.
- `session-storage` separates durable message recipients from the default.
- `participant-context-view` shows who was addressed in shared history.
- `session-participants` scopes context equivalence to chats without group rules.
- `webui` covers creation, completion, highlighting and attention.

## Impact

Update the v1 contract and conformance tests, Python admission, storage and prompt assembly, generated WebUI types, chat controls and session documentation. Preserve older clients through explicit opt-in. Single-agent chats stay unchanged. No agent-triggered turns, external notifications or new dependencies.
