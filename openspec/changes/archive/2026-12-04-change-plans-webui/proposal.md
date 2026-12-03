# Proposal

## Why

Agents can submit durable change plans through the API, but chat gives reviewers no way to inspect or decide them. Reviewers need to see the proposed additions, their dependencies, and known conflicts before deciding whether to apply a plan.

## What Changes

- Show agent-attributed plan cards in chat with the proposed workspaces, projects, agents, and Skills, including links between them and the backend, model, and Skills for each proposed agent.
- Preview detectable conflicts and their effect on dependent items. Recheck current state when the reviewer applies the plan.
- Let the bound reviewer apply or decline a stored plan through explicit controls. Keep declined cards visible and show the recorded outcome of every item after application, including mixed results.
- Mark sessions with plans awaiting review in the chat and session list. Restore cards and status when the reviewer reloads or returns later.
- Provide an applied-plan history with proposer, approver, approval time, and per-item effects, including records whose originating sessions were deleted.

Plan editing, updates or deletions of existing resources through plans, and notifications outside the page are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agent-change-plans` gains a structured proposal preview, advisory conflict checks, and full session plan history through additive HTTP extensions.
- `webui` gains in-chat review, decisions, pending indicators, and applied-plan audit views.
- `webui-shell` gains navigation and reloadable routes for applied-plan history and detail.

## Impact

Update the OpenAPI contract, HTTP conformance coverage, Python plan read paths, and generated WebUI types. The WebUI work spans chat, session navigation, session event recovery, and a read-only audit page. Existing decision operations and application semantics carry forward.
