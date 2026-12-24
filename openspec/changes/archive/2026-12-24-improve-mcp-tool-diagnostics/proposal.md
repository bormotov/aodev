# Proposal

## Why

Blender MCP can discover tools and read an open scene while a separate CLI process fails to load its bundled Python. aodev discards the returned cause, leaving agents to repeat failed calls and operators with only a generic error category.

## What Changes

- Return a short, sanitized excerpt of an explicit MCP tool failure to the agent when safe. Keep the generic failure for unsafe or missing detail.
- Enrich the existing server error record with safe diagnostic text and call context. Preserve the single-record rule and protect credentials, private inputs and raw payloads.
- Reuse the existing Blender guide. Add a copyable instruction for the connection’s managed Skill and show how to distinguish bridge failures from CLI startup failures.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `mcp-integrations` — specify diagnostic selection, disclosure limits, fallback and correlation for explicit tool errors.

## Impact

Python MCP runtime, existing error reporting, Python tests, HTTP conformance fixtures, v1 result documentation and the indexed Blender guide. The existing logging requirements apply unchanged. No new wire fields, configuration, dependencies, migrations or automatic changes to saved connections.
