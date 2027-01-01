# Design

## Context

BoardWork currently mounts BoardResultsList only after opening Results. BoardSessionLinks already receives bounded session data. BoardCardContent and ProjectBoardCard use separate layouts. The pending task-artifact-references change supplies card inputs, per-result outputs and resolution-aware links. Keep that change intact and integrate its API before this one.

## Goals / Non-Goals

Make the collapsed card useful on first render and let users inspect one collection at a time. Keep whole history available with existing details. Preserve the distinction between task inputs and published outputs. Exclude changes to storage format, publication, agent prompts, attachment editing and session ordering.

## Decisions

### Carry two independent windows on read

Extend only v1 board and card GET projections. Detect support through field presence. Keep result_count and add recent_results with id, created_at, outcome, optional summary_excerpt (120 code points) and available author and worker display labels. Add output_artifact_count and recent_output_artifacts entries containing result_id and artifact (TaskArtifactReference). Use arrays even for empty supported collections. Independent windows let a single result contribute several links and older publications remain visible. Filtering only the latest three results would lose those links.

Use a batched read per set of authorized cards in the Python store, following the existing result count projection. Rank by the history sequence and preserve the existing per-result output order. Calculate totals before limiting. Use a consistent snapshot for counts and previews. Reuse artifact resolution and access filtering in the HTTP layer. Keep tool payloads, events and mutation receipts unchanged. Verify that board reads avoid per-card history requests and unbounded summary or document hydration.

### Share controls across layouts

Document Inline collection preview in docs/ui-guidelines.md. Use a shared row with a label button and independent groups of up to three interactive icons. Keep a group's + next to its last icon when wrapping. Allow groups to wrap in narrow panels. Use description for results and attach_file for outputs. Supply native title, keyboard hints and accessible names including the kind and hidden count for each +. Sessions uses its existing icons and activity ranking, with the same label and overflow behavior. Use only one visible + per overflowing group.

For four texts, five outputs and two sessions the layout is:

    Results   [sheet][sheet][sheet][+]   [clip][clip][clip][+]
    Sessions  [chat][chat]

### Separate disclosure state from history data

Keep independent text and output toggles keyed by card. Each + toggles its own inline list, including the previewed items. Show text attribution, time and outcome with a fallback for missing summary. The output list identifies the owning result by time and attribution and reuses exact artifact links. Sessions stays independent. Results opens the existing combined timeline in place of filtered lists. Closing it restores the prior filtered state. A sheet opens that timeline and focuses the identified entry, loading further pages if a refresh moved it. A stale target offers refresh rather than focusing another result.

Share one lazy cursor query per scoped card across history and filtered lists. Render filtered pages from the shared cache. Keep Load more reachable across pages containing no matches, with loading, retry and end states. A separate filtered endpoint would add pagination semantics for a rare action. Reuse host-specific OpenSpec links, disabled status hints, Back navigation and board refresh on board and OpenSpec updates.

## Risks / Trade-offs

- Sparse output history can take multiple pages to explore → preserve the continuation and explain when older pages remain.
- Repeated icons can be hard to distinguish → include timestamps, excerpts or exact selectors in hints and provide keyboard focus indicators.
- Older servers omit previews → retain the count disclosure and lazy history. Treat absent output fields as unknown.

## Migration Plan

Ship additive schemas and server reads before enabling the generated client. Existing clients ignore extra fields. Rolling back either side preserves stored data and existing history.
