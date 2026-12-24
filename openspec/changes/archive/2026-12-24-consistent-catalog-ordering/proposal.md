# Proposal

## Why

The same catalog can appear in different orders on its settings page and in an Agent form. Sorting loaded pages alone can hide an alphabetically early entry until the last page.

## What Changes

- Order directory entries by display name within existing groups in WebUI catalogs, pickers and reference lists for Skills, integrations (native and MCP), agents, roles, projects, backends and models.
- Support opt-in name ordering before pagination for directory queries. Preserve existing v1 defaults and support older servers.
- Preserve selection order, automatic defaults and attachment precedence. Exclude activity, history, search rankings, navigation, configuration precedence and workflow lists.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui` — consistent display order across directory views and selectors.
- `http-api-contract` — optional name ordering for paginated directories with stable continuation.

## Impact

OpenAPI, API conventions, HTTP conformance, Python server and storage queries, generated WebUI client and catalog consumers. No new dependencies or changes to stored assignments are planned.
