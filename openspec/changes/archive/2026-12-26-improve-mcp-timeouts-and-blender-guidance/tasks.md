# Tasks

## 1. Contract and conformance

- [x] 1.1 Follow the API contract workflow to add call_timeout_seconds to MCP settings, create and patch, including omission semantics, bounds and timeout reporting. Regenerate Python and WebUI types and verify with just api-lint and just web-gen-check.
- [x] 1.2 Extend capability-gated HTTP tests and document fixture setup in docs/testing.md. Cover default, override, invalid atomic edits, list/detail, preserved PATCH values, safe bridge and timeout events, history and built-in guide availability. Verify the new assertions detect missing behavior on the previous server.

## 2. Storage and settings

- [x] 2.1 Follow the migration workflow for McpRecord and SQLite reads and writes. Update docs/storage-migrations.md. Test fresh databases, upgrade with existing settings, backup integrity, reopen and rollback on disposable data.
- [x] 2.2 Implement strict create, patch and response mapping in the MCP service. Test 1, 330, 86400, invalid types and bounds, revision conflicts, unrelated edits, restart and isolation across connections.
- [x] 2.3 Add the separate control to McpIntegration.tsx and document both limits in docs/integrations.md. Verify default, validation, save and reload for both transports with component and browser tests and visually inspect the form.

## 3. Runtime and diagnostics

- [x] 3.1 Coordinate runtime, SDK and HTTP read deadlines. Test both transports with short injected limits, idle expiry during a call, progress, cache updates, concurrent edits, cancellation and bounded setup and shutdown. Verify one submission and uncertain completion on expiry.
- [x] 3.2 Extend safe diagnostic handling for bridge refusal, bridge timeout, CLI timeout and local deadline expiry. Test actual error strings, credential sources, OAuth suppression, hostile suffixes and unknown failures. Assert sanitized model input, history and events and one correlated ERROR per failure.
- [x] 3.3 Exercise a 45-second silent success under the default through real stdio and Streamable HTTP clients in a focused integration profile. Verify a shorter configured deadline expires without replay and document how to run the checks.

## 4. Blender Skill and operator guide

- [x] 4.1 Package using-blender and offer it through turn composition. Test packaged discovery, renamed connections, either original execution tool, duplicate prevention, missing roots, disabled tools, access restrictions and same-name overrides.
- [x] 4.2 Write and content-test the Skill and update docs/integrations-mcp-blender-example.md with bridge startup, CLI and authorized shell choices, timeout layers, uncertain outcome recovery, inspection and explicit save/reopen checks. Run just docs-memory and just docs-memory-check.
- [x] 4.3 Validate the instructions on disposable Blender files. Record measured topology for a correct truncated icosahedron and a 1280-triangle counterexample after reopening. Verify the procedure rejects the latter and leaves the live scene intact.

## 5. Integrated verification

- [x] 5.1 Run just py-lint, just py-test, just web-lint, just web-test, just web-gen-check, relevant WebUI browser checks and git diff --check. Confirm no generated drift.
- [x] 5.2 Run just api-lint, just conformance-py and the provisioned MCP and built-in Skill profiles. Confirm the targeted HTTP cases execute without skips.

## Blender verification

The shipped inspection snippet ran against each file after reopening it in a
separate Blender 5.2.2 LTS background process. Edge lengths are world-space
Blender units.

| Reopened fixture | Vertices | Edges | Faces | Face sizes | Components | Closed | Edge length range |
| --- | ---: | ---: | ---: | --- | ---: | --- | --- |
| Regular truncated icosahedron | 60 | 90 | 32 | 12 pentagons, 20 hexagons | 1 | Yes | 0.350487292–0.350487441 |
| Icosphere counterexample | 642 | 1920 | 1280 | 1280 triangles | 1 | Yes | 0.119456872–0.164649814 |

The truncated icosahedron met the face-count and relative edge-length checks.
The icosphere failed both. A separate live Blender process held a disposable
unsaved scene while the files reopened. Its active object, location, vertex
count, and unsaved file state matched before and after the checks.
