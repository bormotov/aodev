# Tasks

## 1. Contract and HTTP coverage

- [x] 1.1 Clarify recoverable MCP errors in `api/openapi.yaml` using the existing tool result shape. Run `just api-lint` and verify generated clients with `just web-gen-check`, regenerating from source if needed.
- [x] 1.2 Define deterministic safe and unsafe failure cases for the MCP fixture in `docs/testing.md`. Extend the capability-gated HTTP test in `api/conformance/tests/test_mcp_integrations.py` to verify sanitized event and history text, generic fallback, continued turns and connection reuse. Confirm the safe-detail assertion fails on the old server.

## 2. Runtime and logging

- [x] 2.1 Add bounded text extraction and redaction in the Python MCP adapter. Unit-test a noisy Blender failure, multibyte text, split secrets, OAuth and environment values, echoed arguments, paths, instructions, controls, malformed blocks and extraction exceptions. Check the 500-character cap and absence of sensitive fragments.
- [x] 2.2 Apply the excerpt only to explicit error results. Extend `test_mcp_runtime.py` and loop tests to check model input, generic private-detail fallback, connection notices, success, timeout, protocol and uncertain completion paths with no replay.
- [x] 2.3 Enrich the existing server failure record. Capture logs through a complete turn and verify one physical ERROR line per failure, safe identifiers and cause, metadata-only fallback and absence of sentinel values at all enabled levels. Document the correlation fields in `docs/integrations.md`.

## 3. Blender instructions

- [x] 3.1 Extend the existing indexed Blender guide with copyable managed Skill instructions. Check the WebUI labels, bridge startup options, direct BLENDER_PATH, live and CLI read-only examples and failure guidance. Verify the guide remains linked and run `just docs-memory` and `just docs-memory-check`.

## 4. Integration checks

- [x] 4.1 Run `just py-lint`, `just py-test`, `just conformance-py` and the provisioned MCP profile from `docs/testing.md`. Verify the diagnostic fixture cases actually run without skips and `git diff --check` passes.
