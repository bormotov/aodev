---
name: taking-project-board-card
description: Load when starting work on a card in the current project's board.
---

# Taking a project board card

Use `project_board_inspect` to find the card ID. On a board with active workers, call `project_board_take` when you intentionally start work in any column. The card moves to In progress and retains its original taker. Keep the returned `worker_id` for completion. On an older board, follow the live transitions to take a backlog card.

A card with unfinished direct prerequisites cannot be taken. The tool returns `board_dependency_blocked` with every blocking card; report them to the user and continue only after they are Done or the dependency is removed. Do not retry in a loop. Reading, editing, linking and finishing existing work remain available while a card is blocked.

The returned `task_context.relations` lists the direct links captured at admission, including prerequisites and provenance with their source selectors. It is a fixed snapshot: later link changes do not rewrite it, and it never includes peer summaries or transcripts. Use the peer IDs with `project_board_inspect` when you actually need their content.

When available, the card's `linked_sessions` includes the invoking session with the `take` origin. It may also show `creation`, `run` and `take_into_chat`. Treat card and session IDs as opaque and use Linked sessions in a supporting board client to follow them. A reference gives no access to the conversation's transcript.
