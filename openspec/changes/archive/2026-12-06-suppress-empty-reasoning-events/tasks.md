# Tasks

## 1. Preserve backend stream diagnostics

- [x] 1.1 Trace current response and event persistence, then add bounded, redacted persistence for backend chunks that are currently lost; verify empty reasoning chunks and usage metadata can be retrieved from the diagnostic record.
- [x] 1.2 Add inference and storage tests covering empty reasoning chunks, metadata/usage, and redaction/size bounds; verify the focused tests pass.

## 2. Suppress no-op content events

- [x] 2.1 Filter empty text and reasoning deltas only at public event construction while continuing aggregation and diagnostics; verify nonempty delta ordering and tool behavior remain unchanged in core tests.
- [x] 2.2 Add regression coverage for empty-only and mixed streams, including usage retention and absence of empty `ModelDelta`; verify the focused tests pass.
- [x] 2.3 Run the relevant Python checks and API conformance tests; verify no-op events are absent while response accounting and diagnostic records remain available.
