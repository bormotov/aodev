# Proposal

## Why

New users should be able to ask an agent how AoDev works and where to configure it. The agent needs a reliable description of the system and a scoped view of its current state to answer those questions.

## What Changes

- Add an off-by-default Agent setting that enables a read-only suite for system structure, entity state, and configuration.
- Derive entity fields and configuration metadata from the API and configuration schemas where available. Describe relationships and identify where users can manage them.
- Provide compact, paginated views of agents, Skills and their origin and visibility, workspaces, projects, integrations, capabilities, backends and available models, and aggregate memory statistics.
- Apply the session's workspace and project context before returning records, counts, or pagination information. Use explicit safe-field allowlists and redaction. Apply the harness's untrusted-data presentation rules to values such as agent prompts and Skill bodies.
- Report safe effective configuration and its location in the WebUI, including when a setting requires file or startup access.
- The suite is limited to inspection. System mutations and change proposals, transcripts, logs, memory entries, and guide Skills are out of scope.

## Capabilities

### New Capabilities

- `agent-system-information` provides scoped system inspection and safe model-facing output.

### Modified Capabilities

- `agents` adds a durable per-Agent opt-in with legacy records defaulting to off.
- `http-api-contract` adds the opt-in to the existing Agent API and advertises support through Info.
- `webui` adds an opt-in control to Agent management.

## Impact

The change affects the OpenAPI contract and generated types, Agent persistence and forms, and the Python server's turn composition and read services. It reuses existing configuration, Skill context, backend catalog, and memory scoping infrastructure. The tool calls run through existing turns and require no additional HTTP endpoints.
