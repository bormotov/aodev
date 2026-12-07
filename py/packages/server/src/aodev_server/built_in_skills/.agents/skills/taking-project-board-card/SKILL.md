---
name: taking-project-board-card
description: Load when starting work on a card in the current project's backlog.
---

# Taking a project board card

Use `project_board_inspect` to find the card ID and confirm that the current column offers the take action. Call `project_board_take` with that ID when you begin the work. The tool moves the card to the destination shown in the transition and records you as the taker. Refresh the board if the action is no longer available.
