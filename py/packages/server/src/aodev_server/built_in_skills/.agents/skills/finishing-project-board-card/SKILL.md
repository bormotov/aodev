---
name: finishing-project-board-card
description: Load when marking completed work on the current project's board.
---

# Finishing a project board card

Use the original `card_id` and `worker_id` from the current assignment. A human may have started the Run you are executing. Use `project_board_inspect` to check active workers and their `assigned_to_you` and `can_finish` flags when you need to confirm the target. Ask for clarification if several workers fit. Call `project_board_finish` explicitly with those IDs and a concise nonblank `summary` of what was done and any remaining caveats. An ordinary chat reply leaves work active. Scenarios publish their own results. A successful finish moves the card to Done when the last active worker completes.

Write the summary so the next reader can act on it: the outcome, checks performed, limitations and follow-up work. When the work came from a decomposition, keep the explanation of parallel branches and their joins. Finishing resolves any provenance link that named this worker to its exact result. Do not retry another worker's finish or rewrite a past result.

Finishing does not require prerequisites to be Done again. A prerequisite may reopen while a worker runs; that worker can still finish, but new starts on the dependent card stay blocked until its prerequisites finish again.

On an older board, confirm that the live transitions offer Finish and call the tool with the card ID.

When offered, supply optional `artifacts` for OpenSpec material produced by
this worker. The summary still explains the actual work. Every artifact uses
the exact OpenSpec change name and namespace, plus any artifact, capability or
section selectors. Give a short nonblank reason when it helps.

```json
{"card_id":"release","worker_id":"release-worker","summary":"Verified the release checklist.","artifacts":[{"kind":"openspec","reference":{"change":"release-plan","archived":false,"artifact":"specs","capability":"release-checks"}}]}
```

Published outputs belong to the new result. Inspect that result for the live
destinations. An unresolved target rejects the fresh finish and leaves the
worker active. Confirm the correct target before trying again.
