---
name: finishing-project-board-card
description: Load when marking completed work on the current project's board.
---

# Finishing a project board card

Use `project_board_inspect` to find the card ID and confirm that its current column offers the finish action. After the work is complete, call `project_board_finish` with that ID. Any project participant may finish the card, and the original taker stays visible after completion.
