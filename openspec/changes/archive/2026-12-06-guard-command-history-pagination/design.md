# Design

## Context

The command history query builds one snapshot from all pages. The transcript already displays `historyError` and exposes the query's `refetch` as its retry action. Session events update a separate set of live command rows that the transcript merges with the last successful history snapshot.

## Goals / Non-Goals

Keep each load independent so that a later retry can request the same valid cursors, and ensure SSE recovery reaches the server. History recovery uses the existing transcript error UI and merge behavior.

## Decisions

- Track the cursors used in a `Set<string>` local to one query execution. Before sending a request with a nonempty cursor, fail if the set already contains it. This handles both adjacent repeats and cycles such as `A → B → A` without imposing an arbitrary page limit on valid histories.
- Reject the query with the existing command history load error. Publishing pages collected before the failure would make an incomplete snapshot appear complete and could replace a complete cached history. A rejected refresh keeps the previous successful snapshot available to merge with current SSE updates.
- Reuse the existing retry action. Each invocation of the query starts with an empty set and no cursor. Ordinary polling and SSE refresh triggers use the same query function and continue to use its abort signal.
- Set the fetch cache mode to `no-store` at the shared SSE request boundary. This bypasses previously cached `410` responses even on the first connection in a new page and prevents caching later responses. The existing reconnect logic still controls the replay cursor and fallback behavior.

## Risks / Trade-offs

- Cursor tracking retains one string per requested continuation page until the load ends. The query already retains all records for that same interval.
- A server could keep returning distinct cursors indefinitely. This change detects cycles and leaves the handling of unique cursors to the existing paging contract.
