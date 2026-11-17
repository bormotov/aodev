# Proposal

## Why

The authenticated WebUI spends too much space on stacked headers, session controls and a narrow transcript while hiding the backend choice for the next message. A compact layout will make more of the session list and transcript visible and put session information where users act on it.

## What Changes

- Replace the global bar with a single compact page header. Put the product mark and collapse control in the sidebar, and keep server implementation, version and capabilities on System.
- Show compact session links with title, activity time, message count and running state. Move rename into the conversation header and expose confirmed deletion through the row and header menus. Put the session ID and configuration in conversation Details.
- Give the transcript the content width and limit only running prose. Preserve existing message presentation and fix assistant text that renders as separate paragraphs solely because it arrived in fragments.
- Use a one-line resting composer with an auto-growing input, an inline Send or Stop action and a visible backend selector for the next message.
- Document the information inventory, tokens and shared interaction patterns. Add component and end-to-end coverage and a deterministic `just web-shots` review command.

## Capabilities

### New Capabilities

- `webui-shell` establishes the canonical shell specification. The archived `add-webui-app-shell` change already introduced this capability and the running UI implements it, but its requirements are absent from `openspec/specs/`. This delta carries forward the shell behavior and incorporates the compact layout.

### Modified Capabilities

- `webui` updates session navigation and management, conversation metadata, composer behavior, transcript layout and continuity, and the placement of server identity.

## Impact

- Depends on the already implemented and archived `add-webui-app-shell` change.
- Affects `web/`, the root `justfile` and ignore rules, `docs/ui-guidelines.md` and the WebUI section of `AGENTS.md`.
- Use `lucide-react` for a consistent icon set and Radix dropdown-menu, popover, tooltip and dialog primitives for keyboard interaction and focus management. Style these with project tokens.
- Use the existing HTTP contract. Session responses can supply a configuration snapshot and backend ID, but expose neither a participant name nor a participant ID. Show participant information only when supported by the contract and use a generic composer prompt otherwise.
- The message fragmentation fix starts with regression coverage across assembly and rendering. Core, server or storage code changes are in scope only if the regression identifies the defect there.
- Message card redesign, new generation captions, tool call and result grouping, entity links, a new problem banner, title generation, expanded System features, additional themes and internationalization are outside this change.
