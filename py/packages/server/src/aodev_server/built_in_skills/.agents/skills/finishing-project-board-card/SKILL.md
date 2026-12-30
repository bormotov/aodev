---
name: finishing-project-board-card
description: Load when marking completed work on the current project's board.
---

# Finishing a project board card

Use `project_board_inspect` to find the card and its active workers. When `project_board_finish` requires a worker, pass the card ID, the exact `worker_id` and a concise nonblank `summary` of what was done and any remaining caveats. Prefer the worker associated with the task context for this work. Ask for clarification if several workers fit. Scenarios publish their own results. A successful finish moves the card to Done when the last active worker completes.

Write the summary so the next reader can act on it: the outcome, checks performed, limitations and follow-up work. When the work came from a decomposition, keep the explanation of parallel branches and their joins. Finishing resolves any provenance link that named this worker to its exact result. Do not retry another worker's finish or rewrite a past result.

Finishing does not require prerequisites to be Done again. A prerequisite may reopen while a worker runs; that worker can still finish, but new starts on the dependent card stay blocked until its prerequisites finish again.

On an older board, confirm that the live transitions offer Finish and call the tool with the card ID.
