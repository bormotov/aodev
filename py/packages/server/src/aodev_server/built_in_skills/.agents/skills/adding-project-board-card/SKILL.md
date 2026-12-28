---
name: adding-project-board-card
description: Load when creating a card to track new work in the current project.
---

# Adding a project board card

Call `project_board_add` with a nonblank title, an optional description and a fresh `creation_id` for this intent. Choose `task_type` from the values offered by the tool when a specific type fits the work. The default is `task`. The tool puts the card in the backlog.

When retrying the same creation, reuse the identifier, title, description and effective type. Use the returned card ID to refer to the card.
