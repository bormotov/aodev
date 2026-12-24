# Design

## Context

The Python MCP runtime handles explicit error results before success normalization. It currently discards all content and calls `report_server_error` with only component, operation and kind. Existing tests explicitly hide "private tool detail". The logging spec already requires one safe record. The v1 loop delivers a recoverable tool result through history and events.

## Goals / Non-Goals

Preserve actionable causes across stdio and Streamable HTTP using the existing tool failure path. Keep successful results, protocol exceptions, transport errors, timeouts, catalog diagnostics, retry policy and connection lifetime unchanged. No Blender-specific runtime branch, automatic Skill installation or changes to user settings.

## Decisions

1. **Select a cause before limiting the output.** Inspect only MCP text blocks on explicit failures. Use a bounded scan (up to 32 blocks and 64 KiB of UTF-8 overall, retaining head and tail for long text). Discard incomplete lines at scan boundaries. Treat adjacent fragments as potentially continuous. Prefer a specific terminal exception or actionable cause over wrappers and repeated warnings. A prefix-only excerpt loses the Python startup error in the motivating case.
2. **Allow only recognizable diagnostic forms.** Start with conservative patterns for common operational failures such as connection refused, permission denied, missing file or executable, and missing module. Extract matched cause phrases and validated details only, such as a simple module identifier in a missing-module message. Reject arbitrary prose, instructions, code, paths, stack frames, serialized objects and raw stdout/stderr dumps. Skip non-text blocks and structured content. This sacrifices some detail for unknown errors while retaining the existing private-detail fallback.
3. **Sanitize once for both consumers.** Compare complete candidates against connection secrets including environment, authorization and refreshed OAuth material, plus echoed input values. Reject unsafe matches before any shortening, including across block boundaries. Never expose secret material via logs or exception chains. Use the existing common diagnostic normalization and redaction as a final pass. Its initial truncation alone could expose a secret prefix. Cap the excerpt at 500 Unicode characters including ellipsis. On ambiguity or extraction failure use the original generic message. Preserve the notice and append any safe excerpt as quoted untrusted data inside the existing tool error.
4. **Correlate at the original reporting site.** Pass the safe excerpt and validated bounded identifiers to the existing MCP runtime error reporter. Use the shared reporter's correlation context and add optional safe fields if needed. Avoid a second log call or raw exception logging. Test the whole loop for duplicate records. Keep operator-only context out of the agent excerpt.
5. **Keep setup operator-controlled.** Extend `docs/integrations-mcp-blender-example.md` with a short block for the connection's Markdown instructions. Explain bridge startup, direct executable path, choosing current scene versus a saved file, and how to report a failure without blindly repeating it. Reuse the guide's two read-only checks. Automatic edits could overwrite operator instructions.

## Risks / Trade-offs

- Untrusted error text can contain secrets or instructions → constrain extracted phrases, test adversarial examples, fall back to metadata only.
- Very large or unusual errors may lose detail → retain bounded tail context and test realistic multiline failures without requiring Blender in CI.
- The same result can be persisted and forwarded to a model → sanitize before constructing the error and verify both paths with sentinel values.

## Migration Plan

Ship the runtime with updated contract descriptions and documentation. Existing connections work unchanged. Reverting the runtime restores generic errors for future calls. Previously recorded sanitized results remain in history.
