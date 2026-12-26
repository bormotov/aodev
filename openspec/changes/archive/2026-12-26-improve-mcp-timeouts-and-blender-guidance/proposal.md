# Proposal

## Why

aodev can abandon a Blender operation after 30 seconds while Blender is still working. An unavailable bridge can produce only a generic tool error, and a successful script can produce the wrong mesh, as happened when an icosphere was saved instead of a truncated icosahedron.

## What Changes

- Default MCP tool calls to 330 seconds for all new and existing connections. Let operators set a per-connection limit independent of idle cleanup and setup timeouts.
- Align the runtime, SDK and HTTP deadlines. Distinguish bridge unavailability, upstream timeouts and local deadline expiry while preserving redaction and uncertain completion warnings.
- Ship an on-demand `using-blender` Skill for turns with Blender MCP tools. Teach mode selection, safe startup, inspection of actual mesh topology and verification of saved artifacts before claiming success.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `mcp-integrations` — configurable execution deadlines, safe failure reporting and Blender guidance tied to available MCP tools.

## Impact

Additive v1 schemas, conformance fixtures, Python MCP service and runtime, session database migration, built-in Skill packaging and selection, WebUI connection editor and documentation. Existing calls can wait longer before failing. Operators can restore 30 seconds per connection. No new dependencies or changes to external Blender software.
