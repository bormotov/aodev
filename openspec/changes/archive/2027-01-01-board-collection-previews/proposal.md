# Proposal

## Why

A collapsed card with two results and three published OpenSpec documents shows only the result count. Users have to open history to discover outputs, even when they already know which document they want.

## What Changes

- In Project and Session views, show up to three result sheets and three output paperclips under Results. Give each group its own + immediately after its icons when it overflows. Each + reveals only that collection. Results opens the complete history.
- Link sheets to individual results and paperclips to their exact OpenSpec targets. Keep input artifacts separate.
- Apply the same inline collection preview pattern to Sessions, preserving activity priorities. Document the pattern in the UI guidelines.
- Supply bounded preview metadata on board and card reads. Retain on-demand history and support older servers.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` — shared collection controls, independent expansion and direct navigation in both views.
- `http-api-contract` — additive result and output previews on v1 board and card reads.

## Impact

Builds on the implemented `task-artifact-references` change. Affects OpenAPI, schemas, HTTP conformance, Python read projections, generated WebUI types, board components, browser coverage and documentation. No new dependencies, persistence changes, agent actions or write operations.
