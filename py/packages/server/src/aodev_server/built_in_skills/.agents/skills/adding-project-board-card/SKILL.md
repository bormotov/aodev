---
name: adding-project-board-card
description: Load when creating a card to track new work in the current project.
---

# Adding a project board card

Call `project_board_add` with a nonblank title, an optional description and a fresh `creation_id` for this intent. Choose `task_type` from the values offered by the tool when a specific type fits the work. The default is `task`. The tool puts the card in the backlog.

When the card comes out of other work, pass `relations` in the same call so the card and its links commit together:

- `derived_from` with `target_card_id` when this card follows from a source card. Add `source_result_id` for one exact result or `source_worker_id` for a worker that is still running.
- `depends_on` with `target_card_id` when this card cannot start before the target is Done.
- `related_to` with `target_card_id` when the cards share context without ordering.

Every relation needs a short nonblank reason in the user's language. Creation links are oriented from the new card: a new card may depend on existing cards, but creation cannot make an existing card depend on it. Use `project_board_link` later for that, because adding a prerequisite to an existing card needs the user's exact approval. Prefer several focused cards with explicit links over one broad card, and tell the user which branches can run in parallel and where they join.

When retrying the same creation, reuse the identifier, title, description, effective type and exact relation list. Changed links conflict instead of reviving removed ones. Use the returned card ID to refer to the card.

When available, the card's `linked_sessions` includes the invoking session with the `creation` origin. A retry keeps the original association. Treat the returned card and session IDs as opaque. Use Linked sessions in a supporting board client to open an available chat.

When offered, pass `artifacts` to record OpenSpec inputs alongside relations.
Supply an exact change name and namespace. A change may be linked as a whole,
or by Proposal, Design, Specs, named capability delta, Tasks or an exact Tasks
section. Include a short nonblank reason in the user's language when useful.

```json
{"creation_id":"verify-release","title":"Verify release","artifacts":[{"kind":"openspec","reference":{"change":"release-plan","archived":false,"artifact":"tasks","section":"2"},"reason":"Follow the release checklist."}]}
```

Use the full archived name and `archived: true` for an archive. Reuse the
same artifact arguments on an identical creation retry. If a target cannot
be resolved, inspect the project and confirm the intended selectors before
retrying the creation.
