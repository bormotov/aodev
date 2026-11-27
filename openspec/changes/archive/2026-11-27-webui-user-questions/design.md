# Design

## Context

See [proposal.md](proposal.md) for the motivation. `Chat.tsx` combines persisted messages with the draft from `turnReducer.ts`. It currently refreshes session metadata and transcript at turn completion. On expired replay it polls until terminal. `Sessions.tsx` renders the running state from `active_turn_id`. The generated API client already has the structured-input paths, event types and session wait flag.

Pending discovery and SSE carry an opaque request ID and a turn ID. The persisted transcript exposes a separate tool-call ID, which links the original `ask_user` call to its result. The resolution receipt and SSE event give the outcome. The persisted tool result carries the accepted answer.

## Goals / Non-Goals

**Goals**

- Use the existing authenticated client, turn lifecycle, transcript and session caches.
- Keep live controls and read-only history consistent across navigation, reload, replay and resolution from another client.

**Non-Goals**

- See the [proposal scope](proposal.md#non-goals). This design uses the shipped HTTP contract, generated types and storage model.

## Decisions

### Discover active controls from the server

On a connection with `user-input`, use pending discovery when opening a waiting or active session and on relevant request, resolution and recovery events. An SSE request signals a refresh. An authoritative pending response determines whether its controls can open. This also covers the gap when a turn starts waiting between initial session fetch and SSE attachment. Key the form by session, turn and request ID so repeat discovery keeps its draft. Ignore responses superseded by newer refreshes, navigation, or confirmed resolution. A confirmed resolution closes only its own request, including when the agent asks again in the same turn.

SSE-only state would make the card depend on retained events. Session status alone cannot supply the question fields.

### Use one accessible form per request

Use grouped radio buttons for single choice, grouped checkboxes for multiple choice and a visible labelled free-text input per question. Use an explicit free-text answer mode so the visible field and option controls can coexist without ambiguous submission. Post one answer entry per question using the generated types. Dismiss uses the dedicated bodyless operation. Use the application strings and existing theme tokens, and expose the arrival and outcome as accessible status updates while leaving the card inline. Render authored text and answers in text nodes.

Disable duplicate actions during the mutation. On 202, mark the request closed and refresh the transcript, session, and cached session lists. On a stale or missing request, reconcile against server state before allowing another attempt. On a retryable or ambiguous failure, retain the form draft while reconciling. Existing problem and authentication handling applies. Submitting through the chat composer would create an unrelated message and conflict with the original active turn.

### Render resolved cards from the linked transcript

Build the read-only view from typed assistant `ask_user` calls and the following tool results linked by `tool_call_id`, using messages across pagination boundaries. For existing results, validate the structured answer entries with `question_id`, `question` and either `selected` labels or `answer` text, or the dismissal marker `{"declined": true}`. Present them with the original questions at the call position. Preserve generic transcript rendering for unrecognized calls or result shapes. A closed question without a recorded answer can appear as unanswered once its closure is known.

Use a single actionable card sourced from discovery until a committed outcome replaces it. Reconcile the live and persisted surfaces in transcript order. The wire request ID is distinct from the call ID, so use request identity for controls and call/result linkage for history. Use the active call boundary from the stream or refreshed transcript for placement when identifiable, with an inline active-turn placement during recovery if the boundary is unavailable. Refresh messages at question and resolution boundaries, including resolution from another client, and use existing authoritative message IDs to avoid duplicate live and persisted output. Retaining only the local submission would lose other clients' answers and fail after reload.

### Keep session activity and stream recovery aligned

Use the capability and `waiting_for_user` to present a visible waiting status in the open chat and both visible and accessible session row labels. The active turn still controls composer availability and Stop. Refresh session detail and list caches when the open chat observes a request, resolution or terminal outcome. Other rows use the server's status from the normal list fetch and refresh lifecycle.

For a capable server that returns `410 events_expired`, refresh the pending request, transcript and session, then try a fresh connection without the expired cursor for the same active turn. If fresh streaming is unavailable, extend the existing terminal polling path to refresh pending input and transcript while the turn remains active. Use the same abort lifecycle as the turn stream. Legacy polling that waits only for terminal could leave a paused turn waiting indefinitely.

## Risks / Trade-offs

- Replayed events or late HTTP responses may describe outdated state → Scope refreshes to the current session and turn, reject superseded results, and keep confirmed closures closed.
- The result can arrive during stream replay or before its mutation receipt is processed → Prefer the persisted linked result and preserve one card as state converges.
- Older or malformed tool data can resemble a question → Validate the expected shapes and retain the existing generic rendering when a structured outcome cannot be recognized.

## Migration Plan

Deploy the WebUI bundle with the existing server and enable the feature through its advertised capability. Roll back by redeploying the previous WebUI bundle.
