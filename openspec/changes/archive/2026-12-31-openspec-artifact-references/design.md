# Design

## Context

The server already reads current and archived changes, documents and individual deltas. The WebUI routes only active change names. useOpenSpecView keeps archive selection, artifact and delta in local state and can fall back to the first delta. Both views share safe Markdown rendering and line-preserving checklist normalization. The repository contains two archived changes named reorganize-webui-navigation with different date prefixes. Archive dates can differ from declared creation dates.

## Goals / Non-Goals

Provide a small read-only reference contract reusable by future board features. Address exact current and archived destinations and support a separate lookup after a move. Leave stored link reconciliation, timestamp evidence from tasks, tracking of previously used archives and all board mutations to task-artifact-references. No persistent IDs, database registry, project metadata files, main specification browser, per-checkbox links or OpenSpec Skill changes.

## Decisions

### Canonical destinations and read contract

Use the existing project URL prefix and add GET /openspec/resolve, operation resolveProjectOpenSpecReference. Advertise openspec-artifact-references alongside openspec. Use a reusable OpenSpecReference schema with the project supplied by the resource scope. Return a canonical reference, project ID, known created date and optional section heading and one-based line. Document the following query fields.

| Field | Meaning |
| --- | --- |
| change | Required directory name, or former active name for archive lookup |
| archived | Default false. True requires an exact archive directory name |
| artifact | Omit for a change. Otherwise proposal, design, tasks or specs |
| capability | Optional on specs only. A supplied value addresses one exact delta |
| section | Optional on tasks only. A nonblank section key |
| lookup_archive | Default false. True searches archives by former name and excludes archived=true |
| created | Optional ISO calendar date for lookup_archive only |

Use strict selector validation and existing bounded safe readers. Restrict explicit deltas to capabilities supported by the existing change API. Keep the Specs tab addressable without a capability to display its ordinary default, empty or skipped state. A named delta must exist. Do not use arbitrary filesystem paths as input. Serve document contents with existing operations. Do not duplicate artifact bodies in resolver responses.

### Archive lookup is explicit

Exact links use the requested namespace only. The UI never adds historical hints to clipboard URLs or tries to repair them. A name reused in Current will address the current instance. An exact archive reference never changes identity.

For lookup_archive, compare the former name with full archive names and names after removing one valid calendar date prefix. Handle already-dated names by exact comparison first and deduplicate by full name. Ignore any current change. Exclude known conflicting creation dates when a hint is supplied. Unknown dates remain possible matches. Select a sole remaining candidate and return its known or unknown creation date. Multiple candidates return 409 openspec_reference_ambiguous with their full names and known dates in deterministic order. Zero candidates return 404 openspec_change_not_found. Resolve the document only after selecting the change. No heuristic based on latest archive, file modification time or artifact presence can establish identity.

Looking up reorganize-webui-navigation without a date returns the 2026-11-25 and 2026-11-29 entries in this project. The future owner of stored links can use candidate evidence to exclude previously matched entries or request a user decision. This read never rewrites a reference.

### Section keys and rendering

Use the top-level plan sections written as Markdown level-two ATX headings in tasks.md. Accept up to three leading spaces and ignore fenced code blocks. Trim surrounding whitespace and optional closing hashes. For a heading such as “2. Storage” take the positive decimal section number before the dot and following whitespace. Otherwise use the exact trimmed heading text. Treat keys as opaque URL data and never as paths. Return the original heading and source line. Expose the same heading descriptors on current and archived Tasks text reads as optional sections metadata so both clients can offer navigation without separate Markdown parsers.

A missing section yields 404 openspec_section_not_found. Duplicate keys yield 409 openspec_reference_ambiguous with matching headings and lines. Keep Tasks visible with a notice, without a false highlight. Preserve read-only checkbox semantics. Bind section controls to safe rendered headings using source positions. Scroll the relevant pane once on explicit navigation after matching text renders. Do not steal scroll position on background refresh. Reconcile a changed response against the current section key before scrolling.

### Routes and state

Keep typed parsing and serialization in web/src/app/routes.ts. Reuse both prefixes and append the same suffix grammar.

    #/projects/{project}/openspec
    #/sessions/{session}/panel/openspec

    /changes/{name}                     /archive/{fullName}
    /changes/{name}/proposal            /archive/{fullName}/design
    /changes/{name}/tasks/2             /archive/{fullName}/tasks
    /changes/{name}/specs/{capability}  /archive/{fullName}/specs/{capability}

All selectors work in either namespace. Encode each segment once. Preserve existing tab and change-only routes. Resolve the project from the host context. Use the address as the single source of selection on supported servers, retaining the existing local flow on older servers. Project and Session views share selection and copy helpers. Push deliberate navigation and use no new history entry for refresh, focus or scroll. Keep panel open/tab settings separate from URL-only selection.

Provide keyboard-accessible section anchors and a Copy link button for the selected target in both contexts, including archives. Preserve the overview link when no artifact is explicitly selected. Keep the tab-only Specs selection distinct from an explicit capability. Do not silently replace an unavailable explicit delta with the first one. Discard stale responses after navigation. Keep archived views read-only and retain current session actions where eligible.

## Risks / Trade-offs

- Reusing an active name or renumbering Tasks can retarget a literal URL. The link identifies the current address, with no guarantee across edits. Stable identity across arbitrary edits would require extra metadata.
- Some archives lack creation metadata. Preserve ambiguity and return candidates for future reconciliation.
- Files can move between resolution and content retrieval. Show an unavailable state with normal refresh and navigation instead of displaying the previous selection.
- An older server cannot resolve sections. Gate new controls on capability and retain ordinary change browsing.

## Migration Plan

Deploy the additive resolver and optional section metadata before enabling enhanced navigation. Existing routes and read operations remain supported. Rollback removes the new capability or restores the prior client. No data migration or repository rewrite is involved.
