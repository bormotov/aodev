# Design

## Context

The HTTP handler currently serializes every record from `list_messages`. SQLite pages by stored sequence, and the in-memory store pages by record position. Agent turns and diagnostics also rely on the stored transcript.

## Goals / Non-Goals

Apply visibility on the HTTP history read while preserving message IDs, storage positions, and the full transcript available to the runtime.

## Decisions

- Give the paginated store read an explicit visibility option used by the HTTP history handler. SQLite applies the predicate before `ORDER BY` and `LIMIT`. The in-memory implementation scans from the cursor and counts visible records while retaining their original positions. In both cases, look ahead one visible record to decide whether to return a cursor.
- Interpret reported token consumption as a positive value in either counter. Treat empty or whitespace-only text and reasoning parts, a missing or blank finish reason, and the ordinary `stop` marker as insufficient on their own. Preserve other nonblank reasons so backend-specific reasons remain visible. The WebUI suppresses empty reasoning blocks and standalone Reflection delimiter markers (`|`, `>`, `-`) even when the same message remains visible because it has a tool call or other content; stored content remains unchanged.
- Keep the existing diagnostic lifecycle. Filtered records and completion diagnostics remain available in storage under the current session retention and deletion behavior.

## Risks / Trade-offs

- Two store implementations encode the visibility rule. Run the same visibility and pagination cases against both.
- Existing sessions can contain legacy rows. Missing fields, nulls, and zero token counters must be handled by the same rule as newly written records.
- A long run of hidden rows can increase the work needed to fill a page. Keep cursor traversal tied to the existing storage positions and have SQLite return only the visible page and its lookahead.

## Migration Plan

Deploy the read-time filter against existing stores. Existing cursors still refer to the same storage positions. A rollback restores the previous history projection using the retained records.
