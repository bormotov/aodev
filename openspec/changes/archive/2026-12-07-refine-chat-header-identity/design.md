# Design

## Context

See `proposal.md` - Why for motivation. The WebUI conversation page renders its
header actions in `web/src/features/chat/Chat.tsx` (`headerActions`): a backend
chip, an agent chip, and a project chip, followed by message count, last
activity, an optional pending-plan chip, and the actions menu. The project is
resolved with `useProject`, and board support is already exposed by
`supportsProjectBoard(connection)` and `projectWorkspaceId(connection)` in
`web/src/features/projects/useProjects.ts`. The board route already exists
(`routeHref({ name: "project-board", workspaceId, projectId })`), and
`Project.board_enabled` is an optional field present when the
`project-kanban-board` capability is advertised.

## Goals / Non-Goals

**Goals:**

- Reduce header noise: no backend badge, no "Agent"/"Project" prefixes.
- Keep the project identifiable on hover (`title="Project"`).
- Offer a one-click shortcut to the project's board when it is enabled.
- Leave the composer and Details behavior unchanged.

**Non-Goals:**

- No API, schema, or conformance changes.
- No change to the per-turn backend selector in the composer, or to the backend
  shown in Details.
- No change to the Projects screen board entry.

## Decisions

- **Remove only the header backend badge.** The composer's per-turn backend
  selector stays because it is the only way to choose a backend per turn from
  chat, and Details still reports the session backend. Removing the read-only
  header badge satisfies the request without losing functionality. Alternative:
  remove the composer selector too - rejected as an unrequested functionality
  loss.
- **Unlabeled identity chips.** The agent chip renders the participant label (or
  agent ID fallback) alone; the project chip renders the project name alone with
  `title="Project"`. This keeps the category discoverable via the tooltip while
  removing the visible prefix. Alternative: keep the prefixes - rejected as the
  noise the change targets.
- **Board shortcut as an icon link.** After the project name, render a
  `lucide-react` board icon (e.g. `SquareKanban`) inside an anchor to the board
  route, using the existing `openNamedProjectBoard(name)` label as its accessible
  name. An icon link is compact and reuses the established icon set. Alternative:
  a text "Open board" button - rejected because the header already wraps at narrow
  widths and the Projects screen already offers a text entry.
- **Conditional on capability and state.** Show the link only when
  `supportsProjectBoard(connection)` and `project.data.board_enabled` are true,
  and build the href from the resolved project's `workspace_id`. This keeps the
  link correct on servers without boards and on disabled boards.
- **Reuse strings and styles.** Use existing `ui.project`, `ui.openProjectBoard`
  and `ui.openNamedProjectBoard`; add only a small CSS rule for the icon link so
  spacing and hover match the chips.

## Risks / Trade-offs

- [Icon-only affordance is less obvious] -> Give the anchor an accessible name
  and a tooltip, matching other header icon controls.
- [Long names plus icon crowd the header] -> The icon is fixed-size and the
  existing `.page-actions` flex-wrap handles narrow widths; the agent chip keeps
  its truncation.
- [Enabled board advertised without support] -> Gate on the capability check so
  the link never points at an unsupported route.
- [Touch devices do not show `title`] -> The accessible name on the link and the
  visible board icon carry the meaning; the `title` is supplementary.

## Migration Plan

None. This is a client-only presentation change with no stored data or API
impact; reverting the commit restores the previous header.
