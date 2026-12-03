# Proposal

## Why

Agents can explain how to configure AoDev, but users still have to create each resource and link by hand. A change plan lets the agent prepare the setup and gives the user a concrete set of additions to review and approve.

## What Changes

- Add an off-by-default, per-agent opt-in for submitting declarative change plans. Validate each submission and return item-level feedback so the agent can correct errors. Store a valid plan as an immutable pending record in the originating session with a readable summary.
- Support new workspaces, projects with workspace-relative directories, agents with scoped configuration and Skill attachments, and managed global Skills. Resolve links to eligible existing resources or to new items in the plan. Use configured backend and model names and a strict allowlist of fields.
- Require an explicit host-managed grant for creating workspaces, global agents, or global Skills. Enforce the proposer's scope and tool authority throughout application. Create new workspaces under a host-configured parent and register them durably.
- Give the session's human reviewer an internal approval action. Record the proposer, approver, and per-item outcomes. Skip creation conflicts, report partial failures, and make repeated approval safe.

## Capabilities

### New Capabilities

- `agent-change-plans` covers submission, scope and delegation limits, review, approval, additive application, and audit history.

### Modified Capabilities

None.

## Impact

The Python harness, SQLite store, workspace lookup, and host filesystem gain internal support for plans. Public HTTP contract and WebUI work are deferred. The plan schema supports create operations and immutable review.
