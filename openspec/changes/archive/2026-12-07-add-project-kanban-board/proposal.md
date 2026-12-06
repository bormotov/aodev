# Proposal

## Why

People and agents working in the same project need a shared answer to “what is waiting, underway, or finished?” A project board makes that state visible across sessions and gives each card a durable reference.

## What Changes

- Offer one optional board per project, initially disabled. Preserve its contents when disabled.
- Start with three required, renameable columns and a forward workflow. Show who took a card into work. Any participant with project access can finish it.
- Provide a dedicated project board view, stable card links, authenticated HTTP operations and project-bound agent tools.
- Offer four on-demand Skills covering the board and the three card actions. Derive current column names and available moves from the same workflow the tools enforce.
- Deliver in three independently testable stages covering core and storage, API and agent runtime, then WebUI.

## Capabilities

### New Capabilities

- `project-kanban-board` covers the lifecycle, workflow and access surfaces of a project's board.

### Modified Capabilities

## Impact

Extends the project database, core protocols, v1 contract, server composition, bundled Skills and Projects UI. Existing deployments gain the feature through capability discovery and per-project opt-in. Custom columns, external issue links, OpenSpec automation and multi-agent claim arbitration are deferred.
