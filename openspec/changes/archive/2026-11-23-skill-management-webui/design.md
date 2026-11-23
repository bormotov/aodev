# Design

## Context

See proposal.md for motivation. The generated API types already include Skill CRUD, cursor pagination, Agent.skill_ids, and captured session.agent.skills. `Agents.tsx` uses TanStack Query, an inline form, and confirmed archival. `Chat.tsx` renders captured settings in ConversationDetails and owns a safe MarkdownText renderer. App.tsx gates agent routes by connection capabilities, while routes.ts owns hash parsing and generation. docs/ui-guidelines.md defines information placement and shared controls.

## Goals / Non-Goals

Provide a complete author-to-attachment workflow using the existing contract and preserve each session's captured values. Reuse route, query, error, focus, and presentation conventions. The feature boundaries are recorded in proposal.md.

## Decisions

### One Skills route and a familiar editor

Add `#/skills` to the Route union, ROUTE_TABLE, routeHref, and App switch. Put Skills beside Agents in the sidebar when connection capabilities include skills. Direct navigation without support renders an explanatory Page and never mounts a fetching Skills component. Keep create/edit state within the Skills page, following Agents, instead of adding separate editor routes.

Use unboxed rows showing name and description, Edit and Delete actions, and explicit Load more. Add an inline labelled editor with name and description inputs and a multiline Markdown body textarea. Show field feedback and ProblemNotice on failure, retain drafts, and disable duplicate submission while pending. Basic body rendering is provided by captured-value disclosure in session Details. Keep project_label out of this editor, and omit it from patch requests to preserve reserved values.

### Shared Skill queries and explicit ID selection

Add a small query hook under features/skills for the existing generated client and paginated responses, keyed by API base URL consistently with current feature queries. Skills management and the Agent selector share list data and invalidate that data after successful mutations. Resolve selected IDs absent from loaded pages with getSkill requests, keeping ID-labelled fallback entries while loading or after a missing-resource response. This gives saved selections names and descriptions without waiting for every page.

Represent selection as an ordered array initialized from agent.skill_ids. Use labelled checkboxes keyed by ID. Retained entries keep their order and newly checked entries append once. Pagination and refresh update available metadata without replacing selection. Editing sends skill_ids only when the ordered selection changes. A deliberately cleared selection sends an empty array. Without the capability, omit skill_ids from requests and withhold selection controls.

A partial list cannot establish that a saved attachment is absent. Missing selected IDs remain selected and explicitly removable. On skill_not_found during save, preserve the entire form, show the problem, and offer refresh. Failed catalogue loading also keeps unrelated Agent edits usable with omitted skill_ids. Existing archived-agent behavior continues to provide no edit form.

### Captured Skills belong in conversation Details

Add a Skills section to ConversationDetails using only session.agent.skills. Show captured names and descriptions, with collapsible bodies for longer instructions. Use the existing disclosure and overlay controls, bounded scrolling, and line wrapping so a large body remains usable on narrow screens. Keep the display independent of live Skill queries and management capability.

An explicit empty skills array shows a no-Skills state. Missing data or a null agent snapshot means capture information is unavailable. This distinction supports older compatible servers without implying that an unknown capture was empty. Existing sessions remain understandable after a live Skill is renamed or removed.

### Reuse Markdown safety and shared visual primitives

Extract MarkdownText to a shared component when adding captured body rendering, preserving its skipHtml behavior, image rejection, protected links, and copyable code blocks. Reuse it in transcript and Skill disclosure, with existing rendering tests protecting both consumers. Reuse Page, Button, EmptyState, ConfirmDialog, and ProblemNotice. Put copy in strings.ts and style through existing CSS variables and the 4px spacing grid.

### Verification follows the user workflow

Extend route and shell tests, add focused Skills and Agent component tests with more than one API page, and extend Chat tests with captured values that differ from live records. Browser coverage should create a Skill, attach it, create a session, then edit and detach the live Skill while inspecting the original capture. Cover deletion conflicts and keyboard/focus recovery in both themes and narrow layouts. Extend the deterministic review fixtures for populated Skills and captured bodies and inspect the resulting images alongside the established web-shots set.

## Risks / Trade-offs

- [Partial Skill pages erase saved attachments] → Keep selection independent of result pages, resolve selected metadata by ID, and omit unchanged attachments from patches.
- [Shared Skill edits silently alter what a session appears to use] → Render session captures directly and exercise them after live edits and deletion.
- [Large Markdown bodies overwhelm compact Details] → Collapse bodies initially and bound disclosure scrolling with wrapping and accessible controls.
- [Older servers lack Skills] → Gate live management and selection requests on capability availability and tolerate optional captured fields.

## Migration Plan

Use the current generated HTTP contract, then add navigation, management, attachment controls, and captured display with their fixtures and checks. Update docs/ui-guidelines.md and AGENTS.md to record the information placement and routes. Release as a WebUI change using the existing server capability negotiation.
