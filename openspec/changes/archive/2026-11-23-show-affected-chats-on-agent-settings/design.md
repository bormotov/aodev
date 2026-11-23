# Design

## Context

See [the proposal](proposal.md) for the motivation and [the WebUI delta](specs/webui/spec.md) for display behavior. `AgentForm` in `web/src/features/agents/Agents.tsx` owns the form and its Save action. The agent loop resolves settings at turn start, so a running turn keeps the settings it started with.

`GET /v1/sessions` accepts an `agent_id` filter and returns newest-updated-first items with `id`, `agent_id`, `title`, `updated_at`, and an opaque `next_cursor`. The Python SQLite store also matches the legacy list-filter key for migrated sessions. The returned `agent_id` represents the durable reference that actually determines the chat’s agent.

## Goals / Non-Goals

Keep the summary local to the agent edit form and compatible with the existing v1 contract. Leave the save handler and turn execution outside the summary’s data flow.

## Decisions

1. **Use the generated sessions client.** Start the query when an existing agent’s edit form opens. Scope it to the connection and agent ID and pass the query’s abort signal through each request. Pass the same agent filter on every page and follow each cursor until it is null. A dedicated aggregate endpoint would reduce payload and round trips for large histories. The list already provides the necessary data, so reuse it for this change.
2. **Count all matching pages using one cutoff.** Capture the current time once when a scan starts and subtract 24 hours. Compare parsed `updated_at` timestamps to that cutoff and include an exact match in the recent group. Use `updated_at` as the same activity signal the sessions UI uses. Preserve API order for equal timestamps. Count each session ID once and include it only if its returned `agent_id` matches the selected agent. Retain the first five recent titles and the two counts in the query result. A five-item request leaves both overflow and earlier totals unknown.
3. **Keep the result advisory.** Render above Save using shared styles and strings, a compact title list, and localized counts. Use the existing untitled fallback for empty titles. Keep the next-turn note visible during loading and failure, and provide a retry that restarts the scan. Associate the query and rendered result with the selected agent so a late response cannot cross forms. Save keeps its existing validation and does not wait for this query. A confirmation dialog would delay the existing save flow.

## Risks / Trade-offs

- Large histories take multiple requests. Use the supported page limit of 200, cancel obsolete work, and keep the form usable during the scan.
- Session updates during a scan can move rows across a cursor boundary. The result reflects a read across pages and can change as chats are created, deleted, or updated. Deduplicate by ID and start a fresh scan when the edit form is reopened or retried.
- A failed or interrupted scan can produce misleading totals if rendered as complete. Publish counts only after the final page succeeds and show an unavailable state with retry on failure.

## Migration Plan

Ship with the WebUI. A UI rollback removes the advisory. The existing v1 API and data schema support either UI version.
