---
name: taking-project-board-card
description: Load when starting work on a card in the current project's backlog.
---

# Taking a project board card

Use `project_board_inspect` to find the card ID and confirm that the current column offers the take action. Call `project_board_take` with that ID when you begin the work. The tool moves the card to the destination shown in the transition and records you as the taker. Refresh the board if the action is no longer available.

When available, the card's `linked_sessions` includes the invoking session with the `take` origin. It may also show `creation`, `run` and `take_into_chat`. Treat card and session IDs as opaque and use Linked sessions in a supporting board client to follow them. A reference gives no access to the conversation's transcript.
