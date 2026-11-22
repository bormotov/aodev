# Design

## Context

The WebUI already has generated types for the agent operations. `NewChat.tsx` still posts inline settings and remembers a backend in `aodev.backend`. Chat uses the session snapshot for its backend and Details. The session response also supplies the configured agent's ID and available participant labels. See [the proposal](./proposal.md) for the change scope.

## Goals / Non-Goals

Use the existing authenticated API client, route table, shared page and dialogs, and generated types. Keep the browser deployable against any implementation of the v1 contract. The design covers the WebUI and its fixtures. Agent persistence and the HTTP contract are supplied by the existing implementation.

## Decisions

1. **Add one Agents route.** Register `#/agents` in the shared route table and render it in `Shell` with a page-level create action, compact rows and shared dialogs for create, edit and archive confirmation. A separate detail route would add navigation for actions users can complete from the list. Use the existing drawer dismissal and page focus behavior.
2. **Scope agent data to the active connection.** Use the shared API client and a connection-scoped query key for cursor pages. Agents exposes Load more in server order. New chat follows cursors to completion so an active agent or remembered choice on a later page is discoverable. The management and picker queries may use different page-loading patterns but share an invalidation prefix. After a successful mutation, update or invalidate matching entries in both. Keep `agents` optional in connection compatibility so session browsing and resumption work on earlier v1 servers. Both feature routes check the capability before querying.
3. **Keep model choices within the backend contract.** Populate the backend selector from `listBackends`. Offer the backend default and the explicit model reported for the selected backend, if any. An unchanged legacy backend or model can be shown as an existing value when it no longer appears in the catalog. Send only changed fields on edit, using `application/merge-patch+json`. When changing backends, clear the old binding with `model: null` unless the user chooses the new explicit binding. A free-form model value would advertise choices the API rejects. Start create with an empty prompt and eight maximum steps and validate a nonblank name and a positive integer step count. Use existing problem and 401 handling and keep other failed saves editable.
4. **Create sessions by reference.** Replace the backend preference with an agent ID keyed by the API base URL. Read it when entering New chat, apply it only if the loaded active records contain it, and write it only after successful session creation. Without an eligible preference, keep the picker unselected. A first-row default would allow accidental selection based on opaque ID order. Build the request from the generated `SessionCreateByAgent` type, invalidate session queries after success and follow the existing conversation navigation. Recover from a stale selection by refreshing agent data and requiring another selection.
5. **Render the conversation from its session response.** Match `Session.agent_id` to a participant with the same ID and kind `agent`. Use its label or the agent ID in the compact header, with the ID and available snapshot configuration in Details. When `agent_id` is absent, preserve available participant information. A separate lookup of the current agent would add a request and could present settings that differ from the historical session.

## Risks / Trade-offs

- Large lists require multiple requests for the native New chat picker. Follow opaque cursors, deduplicate by ID, and distinguish pending or retryable load failures from a completed empty result.
- Archival or deletion can race with an open picker or editor. Keep API errors visible, refresh stale records and apply local list changes only after a successful response.
- Existing test fixtures often assume an empty store can create a chat immediately. Seed active agents explicitly where creation is expected, use unique agent names, and isolate archive state in the shared Playwright server.

## Migration Plan

Deploy the WebUI with the existing v1 API. The new preference starts empty for each server until a conversation is successfully created. Roll back by redeploying the previous WebUI asset bundle. Agents created through the screen persist as normal API records.
