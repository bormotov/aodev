# Design

## Context

Backends and Integrations share `BackendsLayout`, its separator, pane and row styles, and the breakpoint that stacks both panes. Integrations supplies its own width storage key and label. `Agents.tsx` currently owns cursor pagination, the local create/edit state, `AgentForm` and archive confirmation. The Agent API already exposes an individual read for active and archived records.

## Goals / Non-Goals

The design reuses the catalog layout and the current Agent form and API operations. Its scope is the WebUI presentation, navigation and query state.

## Decisions

### Reuse the catalog shell

Use the same split layout and row styles. Give Agents an independent width preference and accessible labels for the list, filter and separator. Move Create agent to the top of the list pane, place Load more beneath the scrolling rows, and retain the current name, backend, model or default, and active or archived status in the compact row. Use textual status alongside any visual indicator. Keep the list mounted across selections so the filter and scroll position survive detail navigation.

### Put selection in the route

Add a typed agent detail entry to the hash route table using the existing ID parser and decoded IDs. Both agent routes share the same capability gate and highlight Agents in the shell. Use ordinary links with the current-row indication and make route focus follow the existing Page convention. Keep create mode local to the page. Cancel creation returns to the previous selection or the empty pane. Cancel editing returns to the list route.

### Resolve details independently of pagination

Use the existing loaded record when available and resolve other linked records through `GET /agents/{agent_id}`. Treat the current workspace as part of the detail query identity. With `agent-scope`, check the returned workspace binding against the same eligibility as `listAgents` before exposing the detail. Scope drafts and pending effects to the active connection, workspace and selection so old responses cannot replace the visible pane. Keep 404 and ineligible states distinct from retryable transport or service failures. Match the filter against the deduplicated loaded rows and keep page retry on the failed cursor.

### Reuse the existing forms and confirmation

Mount the active agent form by selected identity and reuse its payload construction, validation and affected-chat summary. Return the saved record from the submit flow so creation can navigate to the returned ID and edits can refresh the form baseline. Reconcile saved and archived records with the detail and loaded list data, then refresh the existing Agent query family, including New chat. Preserve cursor ordering when the saved agent belongs to an unloaded page. Put the Archive action beside the selected active agent's settings and use the existing confirmation. Replace the form with a read-only summary on successful archival.

## Risks / Trade-offs

- A targeted lookup can complete before the matching list page loads. Show the settings immediately and mark the row current once it appears.
- A local filter covers loaded records. Keep the scope visible and Load more reachable even when no rows match.
- Wide form fields and long model IDs can make the stacked layout overflow. Apply the existing pane sizing rules and verify both themes at desktop and narrow widths.

## Migration Plan

Deploy as a WebUI update. The existing `#/agents` entry point continues to work and the new detail route uses the existing API. Roll back by restoring the previous WebUI build.
