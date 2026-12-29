---
name: taking-project-board-card
description: Load when starting work on a card in the current project's board.
---

# Taking a project board card

Use `project_board_inspect` to find the card ID. On a board with active workers, call `project_board_take` when you intentionally start work in any column. The card moves to In progress and retains its original taker. Keep the returned `worker_id` for completion. On an older board, follow the live transitions to take a backlog card.

When available, the card's `linked_sessions` includes the invoking session with the `take` origin. It may also show `creation`, `run` and `take_into_chat`. Treat card and session IDs as opaque and use Linked sessions in a supporting board client to follow them. A reference gives no access to the conversation's transcript.
