# Proposal

## Why

Each external service currently needs a hand-written adapter. Many desktop applications and hosted services publish their tools through MCP, so one client can make those tools available to agents across providers.

## What Changes

- Let operators register arbitrary local stdio and remote Streamable HTTP servers, test connections, authorize access and inspect every advertised tool.
- Group Native and MCP entries under System → Integrations. Reuse managed Skills and agent and role selection. Default MCP access to off.
- Reuse lazy session connections between turns, close idle connections and report loss of transient state. Preserve ordinary tool authorship, history and errors.
- Prove interoperability with Blender, CADCraft and SolidCraft using a regular octahedron, and with hosted Linear alongside its native adapter.
- Return placeholders for unsupported media. Defer media rendering and model input, a remote desktop bridge, MCP resources and prompts, and per-tool controls.

## Capabilities

### New Capabilities

- `mcp-integrations`: Connection management, authentication, discovery, invocation and session lifetime for MCP servers.

### Modified Capabilities

- `integrations`: Group connections by provider type, adapt readiness and change agent creation defaults.
- `agent-roles`: Apply opt-in MCP access through release defaults, roles and agent overrides.

## Impact

Add capability-gated v1 operations and HTTP conformance coverage, regenerate clients and models, migrate Python storage and update the Python runtime, WebUI and documentation. Use the official Python MCP SDK for negotiated sessions, transports and authorization to avoid maintaining a protocol implementation. Keep the SDK out of core. Declare the existing HTTP Core and AnyIO dependencies for vetted-IP connection dialing and bounded asynchronous discovery, respectively. Preserve native clients and built-in permissions. Real application checks require local software or a separately authorized Linear workspace.
