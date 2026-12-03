# Design

## Context

The Python turn runner supplies a trusted submission context to `ChangePlanService`. The service stores a canonical proposal and can render it as inert review text. SQLite schema 18 stores immutable plans, approvals, and per-item application journal entries. The existing list query filters by session and reviewer but does not distinguish lifecycle state. The executor reads its journal when resuming and accepts an application context from its caller. HTTP currently has neither plan routes nor a session-level event feed.

## Goals / Non-Goals

- Reuse proposal validation, authority checks, and the additive executor behind a node-agnostic HTTP contract.
- Preserve approval and item recovery across process interruption and provide durable reads independently of notification retention.
- Keep the design within the existing reviewer identity model and session access policy. The scope in [the proposal](proposal.md) applies.

## Decisions

### Routes and representations

| Method and v1 path | Operation ID | Success |
| --- | --- | --- |
| `GET /change-plans` | `listChangePlans` | `200`, reviewer-scoped plan metadata page |
| `GET /sessions/{session_id}/change-plans` | `listSessionChangePlans` | `200`, same page restricted to the session |
| `GET /change-plans/{plan_id}` | `getChangePlan` | `200`, plan detail |
| `POST /change-plans/{plan_id}/apply` | `applyChangePlan` | `200`, applied plan detail with outcomes |
| `POST /change-plans/{plan_id}/decline` | `declineChangePlan` | `200`, declined plan detail |
| `GET /sessions/{session_id}/events` | `streamSessionEvents` | `200`, session SSE |

Both lists default to pending review and use an applied status filter for audit discovery. Use metadata in pages and the full review text in detail, keeping page sizes independent of stored prompt and Skill body lengths. Include opaque IDs, timestamps, the lifecycle status, and the submission validation state. Applied details include reviewer approval and typed outcomes with allowlisted fields for created IDs, safe reasons, missing dependency keys, and plan-relative residual paths. Project these fields explicitly from the journal. A separate audit resource would duplicate the plan identity and lifecycle.

Use existing Problem+JSON conventions for malformed requests, unauthenticated callers, and unavailable sessions. Scope plan lookups to the reviewer so foreign and unknown IDs have the same response. Advertise `change-plans` only when the profile supports durable review, application, and session notifications. The existing disk-free conformance profile omits it.

### Trusted application context

Wire a shared plan service through server composition so tool submissions and human decisions use the same storage and event path. Apply and decline take only the route ID and the trusted HTTP viewer resolved by the same mechanism as `getMe` and user messages. A credential change does not alter the stable local reviewer ID. Agent tools receive only the submission entry point and no decision credentials from this feature.

Use the stored originating session and proposer IDs to rebuild live eligibility, workspace roots, registered workspaces, and visible Skill context. Share the relevant context resolution with the turn runner. Recheck the proposer and each item's required policy, references, and target before creation, including cases where the stored reviewer still has access but the proposer has been archived or lost scope. If the origin is no longer usable, report failure for affected unresolved items while preserving journaled outcomes. A snapshot from submission could authorize an addition after its grant or resource context has changed.

### Durable decisions and safe recovery

Claim approval or record decline with a transactional conditional write to the same plan lifecycle. Keep the approval and item journal as the source for application progress. The successful apply claim moves the plan to applying before effects begin. Finalize as applied only after every item has a terminal result. Persist completion together with its event. Keep the execution order dependency-aware and format the final report in stored proposal order.

Use one application owner per plan in the Python server and durable exclusion for competing decisions. Keep the coordination in a shared service rather than constructing a new per-request lock. The contract requires an equivalent single-owner guarantee in implementations that run concurrent workers across processes or nodes. The existing item journal and deterministic resource identities support recovery under the original approval if execution is interrupted. An in-flight retry can wait or resume. After completion, HTTP apply returns the requested lifecycle conflict, while the internal executor can still replay the stored report without repeating effects. A second success response for a terminal HTTP apply would hide the distinction between a fresh decision and a completed plan.

### Session notifications

The existing turn feed ends at a terminal turn event. Use a separate session SSE endpoint with the same heartbeat and framing conventions and a dedicated event schema. Reopening or extending the turn feed would change its terminal behavior and miss decisions taken independently of an active turn.

Record a minimal scoped notification alongside the successful submission, decline, or application finalization. Append one logical event per lifecycle transition. Stream committed events in order with stable session-scoped replay IDs and reviewer filtering. Bind replay to the session and viewer, and return the existing expiration problem for lost history. Use the committed event records to bridge replay to live delivery so a transition during stream setup is visible. On a fresh connection, clients open the stream, read pending plans, and reconcile buffered notifications by plan ID using plan detail. A transient wakeup can accelerate delivery while the durable list and detail provide recovery after retention expires.

## Risks / Trade-offs

- A completed batch can include conflicts or failures. The response keeps a plan-level disposition and explicit item-level results, so clients can interpret both.
- File operations cannot share a database transaction with application progress. Preserve the existing reconciliation and report any journaled relative residual effect.
- A broad event payload could reveal review text to unintended consumers. Authorize and filter before delivery and send transition metadata only.
- Page membership can change while a reviewer decides plans. Use a stable keyset order by submission timestamp and plan ID and bind the cursor to its reviewer and filters.

## Migration Plan

Add the lifecycle and session event storage through the existing SQLite migration and backup path. Preserve schema-18 payloads, reviewer bindings, approvals, and journals. Treat unapproved records as pending, approved records missing terminal results as applying, and approved records with a terminal result for every item as applied. Historical rows remain readable without manufacturing live notifications or inventing a completion timestamp. Keep plan and event authorization independent of raw token strings.

Deploy additively behind `change-plans`. Preserve overall audit discovery after the origin session is deleted. For a binary rollback, follow the store's verified prior-schema backup procedure and account for decisions made after that snapshot and filesystem effects already recorded or created.
