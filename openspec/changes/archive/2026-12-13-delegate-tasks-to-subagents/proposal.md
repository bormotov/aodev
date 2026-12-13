# Proposal

## Why

An agent coordinating several independent assignments needs to start workers concurrently and receive each outcome in its own conversation. Users need visibility into the work and the ability to stop an assignment.

## What Changes

- Configure permitted executors and selection guidance on each agent definition. Enforce per-instance concurrency and delegation depth.
- Launch one agent instance in a linked session per assignment. Deliver each terminal outcome asynchronously through a durable parent queue.
- Support read and stop in the WebUI, preserve independently running descendants, and protect their sessions against recursive deletion.

## Capabilities

### New Capabilities

- `subagent-delegation`: Configure, launch, observe and stop delegated assignments, deliver their results and protect active work.

### Modified Capabilities

## Impact

Depends on `branch-session-on-input` for typed ancestry and subtree deletion. Extends the v1 agent and session surfaces, conformance fixtures, Python agent tools, scheduler and durable storage, and WebUI. Existing agent definitions start with an empty executor list.
