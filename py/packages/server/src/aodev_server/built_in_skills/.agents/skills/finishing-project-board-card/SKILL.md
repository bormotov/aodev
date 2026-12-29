---
name: finishing-project-board-card
description: Load when marking completed work on the current project's board.
---

# Finishing a project board card

Use `project_board_inspect` to find the card and its active workers. When `project_board_finish` requires a worker, pass the card ID, the exact `worker_id` and a concise nonblank `summary` of what was done and any remaining caveats. Prefer the worker associated with the task context for this work. Ask for clarification if several workers fit. Scenarios publish their own results. A successful finish moves the card to Done when the last active worker completes.

On an older board, confirm that the live transitions offer Finish and call the tool with the card ID.
