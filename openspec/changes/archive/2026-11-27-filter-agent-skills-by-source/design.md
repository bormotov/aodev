# Design

## Context

`AgentForm` builds one option map from the managed list, the disk catalog, and the contextual project catalog. It keys each option by its attachment ID or reference and adds fallback rows for saved attachments missing from those results. The managed and disk lists expose pagination controls. The contextual project hook supplies a cursor, and the Agent form currently renders only the project pages already loaded.

## Goals / Non-Goals

Filter the eligible rows within the current form, with catalog requests and the attachment draft owned by their existing code paths. The HTTP contract and runtime Skill resolution stay outside the design scope.

## Decisions

1. Keep an initially empty set of source filters in `AgentForm`. Derive the visible rows after applying existing scope eligibility and deduplicating by reference. A render-time filter works across the three existing catalogs and avoids a new server-side query contract.
2. Add an origin to each option while building the map. Use managed membership for System and catalog `origin` for disk and project rows. Classify a fallback as System when its managed record resolves. Keep fallbacks with unknown provenance visible in All. Typed origins work even when labels are shared or renamed.
3. Use small shared buttons in a labelled, wrapping group. Expose pressed state for each source and for All when the set is empty. Use `type="button"` so keyboard activation leaves the form draft in place. Keep labels in `web/src/strings.ts` and reuse the shared pressed and focus styles.
4. Keep catalog continuation and retry controls independent of the filtered rows. Wire the project catalog's existing next-page action into the picker alongside the managed and disk controls. The disk catalog interleaves origins, so an empty filtered page can still have matches on later pages. Apply the current filter as pages arrive.

## Risks / Trade-offs

- A filter can hide a checked row. Keep the full ordered attachment draft as the source for checked state and save payloads. Returning to All restores access to hidden rows and unavailable attachment controls.
- A namesake from another origin can disappear when filtered. Calculate duplicate-label hints from the full eligible option map so the displayed references remain predictable.
