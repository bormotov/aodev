# Proposal

## Why

Session history currently returns assistant records that only document an internal generation step. The default history should show meaningful conversation activity while preserving those records for diagnosis.

## What Changes

- Include assistant messages that carry content, tool calls, reported token consumption, or a reason that explains why generation ended.
- Filter assistant records with only internal metadata or an ordinary completion marker before paginating the history response.
- Retain filtered records and existing completion diagnostics in session storage for diagnosis.

## Capabilities

### New Capabilities

### Modified Capabilities

- `http-api-contract` defines the visibility rules for assistant messages in session history.
- `http-api-server` defines how visibility affects history pagination.

## Impact

The OpenAPI description, Python HTTP history handler, paginated storage reads used by the handler, and HTTP conformance coverage are affected.
