---
name: taking-project-board-card
description: Load when starting work on a card in the current project's board.
---

# Taking a project board card

Use `project_board_inspect` to find the card ID and check active workers. When the turn context or inspect identifies an existing assignment, continue with its original `card_id` and `worker_id`. A Run can assign you work even when a human started it. Call `project_board_take` when you intend to start fresh work. The card moves to In progress and retains its original taker. Keep the returned `worker_id` for explicit Finish. On an older board, follow the live transitions to take a backlog card.

A redundant Take returns the original worker with `reused: true` when one ordinary assignment matches your membership in this chat. It keeps the original origin and brief. For multiple matches, inspect the choices and clarify the intended worker. Scenarios manage their own work.

A card with unfinished direct prerequisites cannot start fresh work. The tool returns `board_dependency_blocked` with every blocking card; report them to the user and continue only after they are Done or the dependency is removed. Do not retry in a loop. Reading, editing, linking and finishing existing work remain available while a card is blocked.

The returned `task_context.relations` lists the direct links captured at admission, including prerequisites and provenance with their source selectors. It is a fixed snapshot: later link changes do not rewrite it, and it never includes peer summaries or transcripts. Use the peer IDs with `project_board_inspect` when you actually need their content.

On a fresh Take, the card's `linked_sessions` includes the invoking session with the `take` origin when available. Other origins include `creation`, `run` and `take_into_chat`. Treat card and session IDs as opaque and use Linked sessions in a supporting board client to follow them. A reference gives no access to the conversation's transcript.

The admission snapshot can also include `task_context.input_artifacts` and the
output references of prior results. Page the fixed result history with
`project_board_inspect`, `worker_id` and the returned `next_cursor`. To see
whether a destination has moved, inspect the card or its exact result live.
The opening task text and the saved snapshot stay as they were at admission.
