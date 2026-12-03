# Proposal

## Why

Agents can submit durable change plans, but HTTP clients lack a way to review them, make a decision, or read what was applied. A shared v1 contract gives current clients and the future Rust implementation the same review workflow.

## What Changes

- Add reviewer-scoped pending plan lists across sessions and within one session. Plan detail includes the readable summary, validation state, and proposing session, turn, and agent.
- Let the bound human reviewer apply the stored plan or decline it through the API. Apply rechecks current state and returns every item's outcome, including conflicts, dependency skips, and failures alongside successful creations.
- Expose durable applied-plan history with the proposer, approver, and recorded effects.
- Add a session event stream for submitted, applied, and declined plans, including decisions made after the proposing turn ends. Clients can recover current state from the list and detail operations.
- Advertise the operations through a capability and use the existing Problem+JSON format for request and lifecycle errors.
- Scope covers create-only plans and their HTTP lifecycle. UI work, plan editing, and updates or deletes of existing resources are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agent-change-plans` gains HTTP review, decisions, audit reads, and session notifications.

## Impact

- Add v1 routes, schemas, examples, and conventions under `api/`.
- Extend Python HTTP wiring, reviewer-scoped queries, durable lifecycle transitions, and session event delivery around the existing plan executor.
- Add capability-gated HTTP conformance coverage. The contract defines the behavior for future Rust implementations.
