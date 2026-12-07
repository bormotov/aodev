---
name: adding-project-board-card
description: Load when creating a card to track new work in the current project.
---

# Adding a project board card

Call `project_board_add` with a nonblank title, an optional description and a fresh `creation_id` for this intent. The tool puts the card in the backlog. If you retry the same creation, reuse the identifier and the same title and description. Use the returned card ID when referring to the new card.
