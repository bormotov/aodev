# Design

## Context

`read` opens a regular file through the workspace resolver and reads a line range. The same module already has a bounded whole-file reader used by `grep`. CLI turns, regular HTTP turns and the regular server inventory use the shared `build_tools` factory.

## Goals / Non-Goals

`cat` is a read-only tool for a single workspace-relative UTF-8 file. A call takes only `path`. The existing `read` tool handles line ranges, including a follow-up when `cat` reports truncated output.

## Decisions

- Register a separate `CatTool` on the same turn-local `Workspace` as `cd` and `read`. Its model-facing schema describes the single path and the output limit. Existing tool registration gives the call and result the `cat` identity in the transcript and inventory.
- Open the file using the same descriptor-based workspace traversal as `read`. Reuse `_read_whole` with a fresh `_Scan`, decode strictly as UTF-8, and pass the text to `_fit_output`. This reuses the existing file budget, preserves line endings and keeps the truncation marker within the output budget. Close the descriptor on every path and run filesystem work in a worker thread, following the existing read path.

## Risks / Trade-offs

A file may exceed the output budget even when it fits within the read budget. The existing truncation marker signals that the model can use `read` for subsequent ranges. The tool validates UTF-8 across the bounded file before fitting the result, so malformed input produces an error even past the part that would have been displayed.
