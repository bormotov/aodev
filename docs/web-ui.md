# WebUI behaviour

Project board cards use the `project-board-runs` capability for task type selection and run
history. On supporting servers, card creation and type edits preserve the existing workflow fields.
On the project Board, Backlog, In progress and Done appear side by side with their current labels
and counts. Use the card menu to change its type, copy its project link or open previous runs inline.
The conversation panel offers a link to the full board and keeps its session-specific card links.

Run opens the same dialog from either view. From the project, add agents to an empty roster.
From a chat, the dialog starts with that chat's agent memberships and session roles. Confirm to
start a fresh session using the card description as the first user message. Cancel or Escape
returns to the board. Retrying the same launch input reuses its launch ID. If the card type changed,
the dialog reloads it and asks you to review it before running again.

With `task-run-skill`, the shared Run dialog offers an optional searchable **Requested Skill**
picker for exactly one agent on Task, Bug, Feature and Improvement cards. It defaults to **None**
for every launch and queries the project board's effective choices for the selected agent and
ordered session roles. Each choice shows its name, origin and qualified reference; filtering
matches name, description and reference, and the selected description is shown below the list.
Older servers, group forms and Ideas, Review and Debate make no choices request and omit the
picker. Changing the agent, adding a second agent or switching to a scenario clears the selection;
changing roles keeps it only after the new choices confirm it is still effective. A selection
whose choices are still loading cannot be submitted, while a plain launch with no selection does
not depend on a successful choices read. Lost or failed choices explain the problem and offer
Retry or an explicit **None**; a failed launch keeps the request and launch ID for an unchanged
retry, and edited input gets a new launch ID. Attached Skill history in both boards shows the
captured **Requested Skill** name for each run and result, with the qualified reference available
in a disclosure; plain launches and records without that metadata show nothing.

With `project-board-session-summaries`, document icons link to up to three related launch chats.
Each link includes the chat title and launch time in its accessible name and tooltip. Activity markers show running
and waiting sessions. Unavailable chats have muted icons. Select **+N** or **Previous runs** to
see the complete history and saved results. Boards refresh on return, on focus and periodically
while visible. Run history remains available on demand on servers that support runs without
summaries.

## Task and conversation links

Servers advertising `task-session-links` expose each conversation's linked tasks and each card's
linked conversations without changing launch-only counts or run history. In the conversation header
the project chip links to the project page and keeps the `Project` tooltip without a visible prefix.
Up to three linked task type icons follow the chip and precede the panel control; remaining links
open from **+N**. Hints and accessible names include the task title, current status and origins
(`Created here`, `Taken by agent`, `Taken into chat` or `Run`). A task in the conversation's current
project opens in the board panel when that panel is available; other projects, projectless chats and
unsupported panels open the owning full board focused on the card. Projectless chats keep task
navigation, and the conversation draft stays intact when the panel opens in place.

New panel card links carry the card's owning project alongside the session, tab and card. A legacy
panel card address without an owner is resolved through the workspace card lookup before opening: a
matching owner is normalized to the owner-qualified panel address, while another owner or a
projectless chat replaces the address with the owning full board card route. Ambiguous, inaccessible
or missing cards show unavailable instead of guessing by project name.

Project and compact board cards use `linked_session_count` and `linked_sessions` when supported,
showing up to three document icons with origin labels, activity markers, localized association time
and unavailable entries. **+N** opens the complete inline linked-conversation list with pagination,
origins and disabled unavailable entries while **Previous runs** keeps the separate newest-first
launch history and saved results. On servers without the capability, the full board retains legacy
launch previews through the existing run history endpoint and makes no link requests; the compact
board keeps its launch-only detail view. Moving or deleting a session refreshes task, board and
linked-session data, and historical links survive membership changes.

The project Sessions table adds a Tasks column with direct full-board links. One task shows its type
icon (with the type name as the icon tooltip) before its title link; multiple tasks use the same
compact icon and **+N** overflow; no tasks leave an empty cell. Task links and overflow menus are
keyboard and pointer operable without triggering the row menu or other row actions.

The compact session board offers **Take into chat** as the leftmost card action in an eligible
conversation in the card's current project, from both card rows and card details. It uses the
left-pointing Take icon and directly posts the card title (followed by a blank line and the original
description when nonblank) to the card's take-into-chat operation. It does not open the Run dialog or
alter the composer draft, cursor, selection, recipients or backend. The accepted message appears once
and continues through the normal turn stream; a lost or failed attempt reuses its request ID on retry,
while a successful deliberate repeat uses a fresh ID. The action is hidden for unsupported servers or
ineligible sessions (another project, delegated, active turn, waiting for input or running scenario)
and is not offered on the full project board.

## Task workers and results

Servers advertising `task-result-history` use the v2 board workflow writes for Take, Finish, Run and
Take into chat. The older v1 workflow routes remain in use only without that capability; a retired
route response explains that the connection must be refreshed before retrying. On supporting servers
the human Take action starts a new worker from every column, including Done. Both the Project and
Session boards show the active worker count and name a sole executor on the collapsed card.
Expanded details show the executing roster in order, origin, start time and available conversation.
A manual worker uses its actor as the executor. The **Started by** label identifies a different
initiator, such as the human who launched a Run. **First taken by** records the historical taker,
and each result credits its own author. A group launch counts once. Only an In progress card with
zero workers, including a renamed In progress
column, shows the accessible **No active workers** warning and offers starts without Finish.

Finish opens one shared dialog on both boards. It shows the task, selectable ordinary workers and a
required multiline Result field. Choices show the executor, origin and start time, with a short
worker identifier for otherwise identical choices. Multiple eligible workers start unselected, whitespace-only results
cannot be submitted and duplicate clicks are suppressed. **Finish** appears before the neutral
**Cancel** in the action row, Escape dismisses without writing and focus returns to the opener. A
concurrent conflict keeps the entered text, refreshes the card and requires an explicit new target
instead of silently choosing another worker. Scenario-controlled workers are never offered for
manual Finish. Retried Take and Finish requests keep their request keys until the payload changes
or succeeds.

Both boards offer an expandable **Results (N)** section that loads on demand, never on board load.
Entries appear newest first with a textual completed, failed or cancelled label, time, available
author and worker attribution, summary, an inline document disclosure and an accessible conversation
link or unavailable label. Legacy documents remain readable when summaries are absent, failures and
cancellations stay textual, and older pages load through the continuation cursor. Loading, empty,
error with Retry and unavailable source states stay inside the section. Result caches are scoped by
connection, workspace, project and card, refresh on board changes and window focus, and stay
independent of linked sessions and previous run history. On servers without `task-result-history`,
neither worker, history nor stalled UI is inferred, and direct Finish keeps its previous behaviour.

When the server supplies collection previews, the collapsed card also shows up to three recent
result sheets and up to three output paperclips inline under **Results**. Each group gets its own
visible + only when its total exceeds three, and each + expands only its own list: the text list
keeps attribution, time, outcome and the bounded summary excerpt, while the output list identifies
each owning result and reuses the exact artifact links. One lazy history request per card serves
the text list, the output list and the full **Results** timeline; nothing is fetched until a control
opens, and the lists restore from the shared cache after the full history pages. The **Results**
label still opens the complete history, and the two expanded lists stay open independently of each
other and of the full history. A sheet opens the full history focused on that exact result, loading
further pages if a refresh moved it; a stale target offers a refresh instead of focusing a different
result, and collapsing restores focus to the Results control. A paperclip follows its exact
OpenSpec target in the current host, and Back restores the board. Filtered lists keep the entire
paged collection reachable, including pages with no matches, with loading, retry and end states.
Older servers omit the preview fields, so the Results control and on-demand history
remain unchanged, and a missing output window never hides supported result sheets.

Both boards also group linked Sessions behind a shared label and icon row: up to three sessions
with a separate + for overflow. Waiting sessions come first, then running ones, then the rest, each
tier ordered by latest association. Available icons link to their chat with the title and localized
association time in native and accessible hints; unavailable ones stay muted and disabled with the
same hints. The + opens the complete linked conversation list inline with origins when the server
supports them, while the separate newest-first launch history and its results remain available.

## Task relations

Servers advertising `task-relations` add each card's direct `relations` and unfinished direct
`blockers` to board and card reads. Older servers omit both, and the UI treats them as empty and
hides relation controls. One link has an opaque ID shared by both endpoints, a direction relative to
the card being read (`Derived from`/`Produced`, `Depends on`/`Blocks` or `Related to`), peer title
and column, short reason, creation time and any source result or worker selector.

A blocked card keeps a visible lock and links to every unfinished direct prerequisite outside any
collapsed details, wrapping as needed. Both boards stably place unblocked cards first inside each
column, keeping the server order within each group. Take, Take into chat and Run are disabled for a
blocked card with the reason available, while Finish keeps its ordinary eligibility. The expandable
**Links** group shows Derived from, Produced, Related to, Depends on and Blocks with scoped
navigation to each peer, its column state and the reason; entries are keyboard operable. Each
expanded result lists only the tasks produced by that result. Following a peer opens it in the
owning board context and Back restores the previous location without starting work or changing
links. Refresh after `board.updated` removes a lock when its last blocker reaches Done or a link is
removed, without moving the dependent card.

Admission conflicts show the same blocker references instead of a generic failure. An agent start
blocked by prerequisites returns a structured tool error with every blocker, so the card is never
started partially.

## Task artifact references

Servers advertising `task-artifact-references` add `input_artifacts` to board and card reads and
`output_artifacts` to each result. Older servers omit both, and the UI hides every artifact control
without making artifact requests. An input belongs to its card; an output belongs to one immutable
result. Entries with no links render nothing.

Both boards show card inputs under an expandable **Artifacts (N)** control and each expanded result
shows its own outputs under **Artifact outputs**. Entries are grouped by exact change identity. A
group heading shows the readable change name, keeps the full archive directory name as its tooltip
and marks archived targets. Each entry shows a document icon, its document type (Change, Proposal,
Design, Tasks or Specs with the delta capability) and the Tasks section heading when the server
supplies one, falling back to the section key. Available entries are keyboard-operable links to the
exact selection in the same context: the project OpenSpec tab on the full board and the session's
OpenSpec panel on the compact board. Unavailable and ambiguous entries stay as text with a visible
status badge instead of a misleading destination; their reason remains visible when present.

With the same capability, current and archived change details in both OpenSpec views offer a
collapsible **Linked tasks** list from the reverse board read. Each card appears once with its title
linking to its board card, its current column, every applicable **Input** or **Result** role and the
number of matching results. Following a task opens the owning board context as an ordinary route
link: it creates no session, submits no turn and keeps Back working. The list stays absent when the
board, OpenSpec, the capability or card access is unavailable, so the document remains readable on
its own. `board.updated` refreshes board, result and reverse reads; `openspec.updated` refreshes
documents; manual OpenSpec refresh re-reads the linked tasks.

## UI modules and action placement

The shell and page layout live in `web/src/app`. Feature modules in `web/src/features`
own form state, API calls, capability checks and focus destinations. Shared controls live
in `web/src/components`. Use `Button` for text, `IconButton` for actions that always
use an icon, and `ActionButton` for a labelled action with a recognizable compact icon.
Put whole-form controls in `FormActions` and controls scoped to a field or list in
`InlineActions`. Use `ConfirmDialog` for irreversible changes and `Menu` for secondary
actions that need overflow. Keep user-facing labels in `web/src/strings.ts` and shared
styling in `web/src/style.css`.

## Visual review

- `just web-shots` writes deterministic review screenshots (conversation, chat commands, empty chat, System with
  its configuration snapshot, the Backends list, a selected backend, the Integrations catalog grouped into
  Native and MCP with selected native and MCP details, narrow viewport, Projects list and detail, project
  boards, linked task and session views, the Sessions Tasks column, Board Run actions, project deletion
  confirmation, the project OpenSpec navigator, the OpenSpec session list and icon commands,
  archived Tasks links with wide tables and code, and unavailable delta and ambiguous section
  notices at wide and narrow widths, Skills management, Agent selection,
  inline board edit review with a long diff at desktop and narrow widths, task workers and expanded
  results with long summaries at desktop and narrow widths, expanded Links groups with blocker locks
  at desktop and narrow widths, grouped card artifacts with per-result outputs, linked board tasks
  in an archived OpenSpec change, inline artifact removal review at desktop and narrow widths, the
  shared Finish dialog, and
  current attached Skill bodies across blue, brown and sand
  palettes in both themes) to the git-ignored `web/screenshots/`. It serves the built UI over fixed API
  fixtures with a fixed browser clock, locale and time zone so the images are reproducible. Use it for
  visual review; see [the WebUI guidelines](ui-guidelines.md).

## Sign-in and navigation

- The UI consumes `#token=` login links before hash routing, persists the server URL and token in
  local storage, and verifies credentials with a protected request. A 401 returns to sign-in;
  sign-out clears stored credentials. `aodev token --url` prints a login link and `--rotate`
  rotates a file token. Unknown routes and missing sessions have separate not-found views.

## Sidebar sessions

- Sidebar sessions are grouped by stored project via
  `web/src/features/sessions/groupSessionsByProject.ts`: every project in the active workspace appears
  in server order, projectless sessions follow in a final No project section, and each project
  row has a separate disclosure, project name link, New chat action and settings menu.
  An enabled board adds a direct Board link, including for projects with no chats.
  Root sessions are indented under their project while branch nesting, activity sections and Older
  sessions remain intact. Disclosure state is scoped to the API connection and workspace; filtering
  temporarily reveals matches. With `session-project-move`, a session's overflow menu offers Move to
  with every workspace project followed by No project. The current membership is marked and disabled;
  a move patches only `project_id`, keeps the conversation open, expands its destination and refreshes
  the session, sidebar and project Sessions data. Legacy connections do not show the action. Filtering
  searches only already-loaded pages and says so; it is not server-side search. Local calendar date
  buckets remain only in compact last-activity labels. Keep paging, rename and delete working
  alongside them. The expanded desktop sidebar is resizable through its separator, with a 260-pixel
  default, 220–420 pixel bounds and a width remembered under `aodev.sidebarWidth`; Home or a
  double-click restores the default, and the control is hidden while collapsed or in the narrow
  drawer.

## Project workspace

Select a project name in the sidebar to open its last available tab. The preference is saved
per server connection, active workspace and project. Board is the default when enabled.
Sessions is the default for other projects. The Board shortcut always opens Board directly.
Use Project settings in the project header or the sidebar menu to open the project editor.

| Address under `#/projects/<project-id>` | Destination |
| --- | --- |
| `/board` | The project's enabled board |
| `/board/cards/<card-id>` | A card on that board |
| `/sessions` | All current project sessions, with cursor pagination and New chat when supported |
| `/openspec` | Changes and archive for a directory-backed project with OpenSpec enabled |
| `/openspec/changes/<change-name>` | A current change and its artifacts |
| `/openspec/archive/<full-archive-name>` | An exact archived change and its artifacts with OpenSpec reference support |

Tab addresses restore the selected project and destination on reload. Sessions includes agent
memberships, message counts, activity and the same row menu as the sidebar. Sidebar filtering
and pagination are independent.

The project OpenSpec tab keeps a resizable Current and Archived navigator beside the selected
change on wide screens and stacks them on narrow screens. Both groups start expanded, collapse
independently and sort by declared creation date newest first with unknown dates last and full
names as ties. Rows show a readable name and compact completed/total task count; archive date
prefixes are hidden from the label while the title hint keeps the full archive identity and
creation date. Filtering matches change names without reordering or regrouping, and the
navigator scrolls independently of the reader. The separator supports pointer dragging, arrow
keys, and Home or double-click reset, remembering its width under `aodev.openspecNavWidth`.
Each group keeps its own loading, error and retry state so one failing list does not block the
other. With no selection the detail pane prompts for a change, or shows an empty state when both
groups are empty. The detail pane shows compatibility, schema, goal, creation date and progress,
artifact tabs with statuses, delta capability selection, manual refresh and link copying.
Tasks render once on the Tasks tab from the tasks artifact, preserving
headings, nesting and API-matched read-only completion state including nonstandard markers. The
reader wraps prose and long tokens while wide tables and code blocks scroll locally without
widening the page. Project OpenSpec browsing creates no session and never offers chat actions.

The OpenSpec conversation panel keeps sequential list and detail navigation with the archive on
the list. Navigation and action controls are buttons, keeping change names, artifact tabs and
content readable. All commands are icon-only buttons from the central Material Symbols map with
localized titles, accessible names and keyboard focus hints; disabled commands stay unavailable
with their reason visible and described. Commands use the ordinary turn path once with the
current change name when applicable, keeping the agent-turn indicator and chat draft intact.
Return, refresh and Copy link are icon buttons. Navigating and copying links preserve the chat
draft and submit no turns. Reads refresh on `openspec.updated` and on manual refresh.

### OpenSpec links

With `openspec-artifact-references`, both `#/projects/<project-id>/openspec` and
`#/sessions/<session-id>/panel/openspec` accept the same selection suffixes.

| Suffix after the change address | Opens |
| --- | --- |
| No suffix | The change overview |
| `/proposal`, `/design` or `/tasks` | The named document |
| `/tasks/<section-key>` | Tasks scrolled to the selected heading |
| `/specs` | The Specs tab in its default, empty or skipped state |
| `/specs/<capability>` | The exact delta spec for that capability |

A change address begins with `/changes/<change-name>` or
`/archive/<full-archive-name>`. For example,
`#/projects/release-plan/openspec/archive/2026-12-01-readable-archive/tasks/2`
opens the archived Tasks document at section 2. A section key comes from the number
in a heading such as “2. Review” or from the heading text for an unnumbered section.
The Sections list provides keyboard-accessible links. An unavailable or ambiguous
heading leaves Tasks readable and shows a notice.

Copy link preserves the literal address. Reload, Back and Forward restore its selection.
A current change name addresses the directory that currently has that name. If the change
moves to the archive, the old current link becomes unavailable until that name exists in
Current again. An archive link keeps its full directory name. Editing a Tasks heading
or its number can change what its section key resolves to. A missing named delta shows
an unavailable state with a link to Specs.

To find an archived change by its former current name, explicitly request
`lookup_archive=true` on the project OpenSpec resolver. A `created` hint uses the declared
creation date and retains entries with unknown dates. If several candidates remain,
the API returns their full archive names and known dates. The WebUI follows the literal
address and leaves this lookup to callers who request it. See the [API conventions](../api/CONVENTIONS.md#openspec-projects).

Servers with the original `openspec` capability continue to support current change links
and local artifact and archive selection.

## Inline board edit review

When the server advertises `project-board-edit-approval`, a pending `project_board_update`
proposal renders as an inline form in chat at its assistant tool call, or at the end of the
transcript when the call cannot be placed yet. It names the requesting participant, project,
card and short reason, and shows the server-provided unified diff for changed fields only as
literal text. Context, additions and removals keep their prefixes and use distinct non-color
styling. `Apply changes` is the filled primary action first; `Reject` is the neutral last
action. Keyboard and narrow layouts keep that order. There is no reusable `Allow in this chat`
choice, composer text and Enter never decide an edit, and an incomplete or unknown preview
shows `Reject` only rather than falling back to a generic approval button.

Each answer binds the request and preview IDs and prevents duplicate submission while in
flight. A lost or ambiguous response reconciles pending requests and terminal history before
offering a retry, and the answer endpoint is never called twice for a committed decision.
Terminal reviews show a labelled outcome and stay read-only. A review invalidated by another
writer shows `Card changed — stale` with guidance to ask for a new proposal. After reload,
completed reviews remain in transcript order with their comparison and outcome. Review history
stays independent of ordinary tool approvals and is not requested on servers without the
capability. The composer draft survives review updates and resolution, and group chats attribute
each request to its own participant.

## Inline relation review

With `task-relations`, a protected `project_board_link` or `project_board_unlink` proposal renders
the same inline form at its assistant tool call or at the end of the transcript. It names the
requesting participant, project, agent, both cards, their bound revisions, the operation, kind and
direction, the short reason, the blocking effect, the exact relation ID for removal and any source
result or worker. `Approve link` is the filled primary action first; `Cancel` is the neutral last
action. Both answers send the exact `preview_id`; a reusable `Allow in this chat` choice is never
offered, and an incomplete preview shows `Cancel` only. Denial applies nothing. A stale decision
shows its outcome, and a dependency that now closes a cycle shows the complete cycle. Terminal
relation decisions stay read-only with their preview and outcome while the transcript is open;
after reload the resolved review is not re-requested and the board shows the applied link. An
ordinary card edit review keeps its separate rendering.

## Inline artifact removal review

With `task-artifact-references`, a `project_board_detach` proposal renders an inline form at its
assistant tool call, or at the end of the transcript until the call can be placed. It names the
requesting participant, project, agent, card and the exact stored link, and shows the displayed
target grouped by change with its document type, section heading, archive state and availability,
plus the link reason and the requested removal reason. `Approve removal` is the filled primary
action first; `Cancel` is the neutral last action. Both answers send the exact `preview_id`, a
reusable `Allow in this chat` choice is never offered and an incomplete preview disables both
decisions rather than falling back to a generic approval.

A broken or unavailable input can still be removed by its stored identity. Terminal reviews show
`Removed`, `Rejected` or `Failed` and stay read-only with the same comparison. Denial or an
interrupted, stale or lost review removes nothing and a later attempt needs its own review. The
ordinary edit and relation reviews keep their separate rendering.

## Capability gates

- When the server advertises `agents`, the sidebar exposes Agents and New chat. New chat selects an
  active agent by ID and remembers the last successful choice per API base URL. Conversation identity
  and current settings come from the session response, not a fresh client-side agent lookup.
  Agents uses the same list-and-detail catalog as System Backends and Integrations: `#/agents` lists
  eligible agents, `#/agents/<id>` selects one, and the panes keep an independent width preference,
  local filtering over loaded pages and the existing create, edit and archive flows.
- When the server advertises `multi-agent-chats`, New chat can create an ordered group of up to four
  named agent participants. In a group conversation, Responders selects who answers the next message;
  each answer is attributed by participant name. Stop ends the active participant, while Stop all
  cancels the shared message and queued answers. A reconnect reloads transcript, queue and approval
  state from the session API, and a cancelled partial answer remains visible once in history. While
  any group answer is running or waiting, keep the draft editable and disable Send and Enter; approval
  and stop actions remain available. After a server restart, clear the interrupted group queue and
  stale waits from the refreshed session state so the preserved draft can be sent again. Existing
  single-agent chats keep their ordinary durable wait recovery.
- When the server advertises `skills`, the sidebar exposes Skills at `#/skills`. Direct navigation
  without that capability shows an unavailable state inside the authenticated shell and makes no
  Skill requests; session-resolved Skills already supplied by the server remain viewable independently of this capability.
- When the server advertises `projects` and reports an active workspace, the sidebar exposes
  Projects at `#/projects` for paginated listing, creation, editing and confirmed deletion.
  Project directories are optional and workspace-relative. Direct navigation without support shows
  an unavailable state inside the shell and makes no project requests.
- `task-session-links` gates header task icons, the Sessions Tasks column, linked-session previews
  and lists, owner resolution for legacy panel addresses, and Take into chat. Without it those
  controls are absent, no new link or take endpoints are requested, and only legacy run previews
  and history remain.
- `task-relations` gates blocker locks, grouped Links sections, produced-task lists, relation-aware
  start disabling and inline relation reviews. Without it cards keep their previous shape, no
  relation fields are required, and ordinary board edits and approvals are unchanged.
- `task-run-skill` gates the Requested Skill picker in the shared Run dialog and its choices read.
  Without it the dialog makes no choices request, offers no picker and sends no `skill_ref`;
  run and result history still show requested Skill metadata when a server supplies it.
- `task-artifact-references` gates grouped input and output artifact sections, linked board tasks
  in both OpenSpec views, and inline artifact removal review. Without it no artifact field is
  required or rendered and no reverse read is requested; manual creation and Finish forms are
  unchanged.

## Settings relationship map

| Relationship | Where it is set or assigned | Where it appears in reverse |
| --- | --- | --- |
| Agent selects an executor | Agent settings, Delegation | Executor's agent settings, Agents selecting this executor |
| Agent selects a backend | Agent settings, Backend | System → Backends, Agents selecting this backend |
| Agent selects an integration | Agent settings, Integrations (Native or MCP) | System → Integrations, Agents selecting this integration |
| Agent directly attaches a managed Skill | Agent settings, Skills | Managed Skill settings, Agents directly attaching this Skill |
| Integration references a managed Skill | System → Integrations, saved Markdown instructions | Managed Skill settings, Integrations referencing this Skill |
| Session belongs to a project | New chat, Project selection, project new-chat action or session menu → Move to | Project settings, project Sessions tab and grouped sidebar |
| Disk Skill belongs to a project | Skill file in a stored project's configured directory | Project settings, Project Skills |
| Session uses an agent | New chat, Agent selection | Agent settings, Chats affected by these settings. The summary uses a 24-hour cutoff, shows up to five recent titles, and counts the remaining chats. |
| Session selects extra roles | New chat, Agent role in this chat | Role settings, Agents and sessions referencing this role. Archived roles stay referenced by sessions and are reported as unavailable until restored. |
## Integrations and MCP connections

When the server advertises `mcp-integrations`, System → Integrations groups the catalog into Native and
MCP headings using the Skills navigation pattern. The left pane manages a resizable, scrollable,
filterable list of names and configuration statuses; selecting a row updates the deep-linked
address `#/system/integrations/<id>` and shows only that connection's settings. Native-only servers keep
the flat native list and do not offer MCP creation.

MCP detail lets operators choose stdio or Streamable HTTP, edit the argument vector, write-only
environment values or secrets, set the idle timeout and edit managed instructions with the same
Markdown editor as native integrations. Created and edited secrets are never rendered after save;
removing an environment name or clearing a stored secret is an explicit change. Test connection and
Refresh catalog run probes and surface sanitized diagnostics without changing the saved draft. Delete
uses a confirmation dialog and reports a conflict when an agent or role still references the
connection.

OAuth connections show their authorization status, an Authorize or Authorize again action, an
authorization link while a browser consent flow is pending, a status check, and Disconnect once
authorized. Returning to the window checks status again; denial, retry and expired grants keep the
control available. The tools section renders every advertised tool with its description and formatted
input schema, supports a local filter over names, descriptions and schemas, and deliberately has no
per-tool switches. Refreshing replaces the complete snapshot and shows the refreshed status or
diagnostic.

Agent creation preselects native integrations and leaves MCP entries unchecked unless the chosen role
grants them. Bulk selection and clearing include the combined catalog, manual choices survive catalog
refreshes and workspace scope changes, and edit forms keep saved selections. Role and agent layered
editors show MCP entries in the same integrations group with system, role and agent columns, support
enable all, disable all, per-item reset and reset all, and preserve unsaved drafts while refreshing.

# Skills and Projects settings links

The Skills page uses `#/skills` as its selection prompt. Selected entries use
`#/skills/<catalog>/<id>`, where catalog is `managed`, `project` or `disk` and
the Skill ID is percent encoded as one path component. For example,
`#/skills/project/02480287150955ecb1a4ca1d56bab602` selects a project Skill by
its catalog ID. Projects use `#/projects` as the prompt and
`#/projects/<project-id>` for a selected project; the project ID is likewise
encoded as one component. These links restore selection on reload and support
browser Back and Forward.

The Skills list groups managed, project and disk catalogs in that order. Each supported catalog
keeps its own pagination and retry state; filtering applies across loaded rows. Project Skill
addresses use the catalog entry ID, while managed and disk addresses use their catalog IDs. The
Projects list shows projects from the active workspace and their workspace-relative directories.

## Ideas runs

Servers that advertise `scenario-runs-ideas` add Ideas to the board's card types.
The Run picker requires two to four participants for Ideas and lets the user
set a proposal limit from 1 to 10 per participant. The default is 3. Any card
run can attach a completed result from the project.

The new chat shows the current phase, completed steps and failures. Stop ends
the scenario. The result displays tied ranks, unscored options, authors,
vote counts, score ranges and objections. Open a result from card history
even if its original chat has been deleted.

## Review runs

Servers that advertise `scenario-runs-review` alongside `scenario-runs-ideas`
and `project-board-runs` add Review to the board's card types and run picker.
Ideas-only servers keep Ideas controls and do not send Review fields. The Run
picker requires two to four participants, a draft holder selected by roster
position (including repeated agent IDs with distinct names) and an integer
round limit from 1 to 10, default 3. Launch requires a nonblank card
description, which starts as the entire draft; an attached project result is
reference material only. Cards that store both task types render the result in
history even when the original chat is unavailable.

While a Review is active, the conversation shows the current round and limit,
phase, settled and total steps, failures, the current draft, threaded comments
with replies and decisions, and Stop. The composer stays unavailable until the
run settles. Each open blocking thread offers Close only when the run is active
and its card/run location resolves; the inline explanation says that closing
accepts the risk and records the user's decision. Closing refreshes the session
and progress; a conflict explains that the blocker changed and refreshes the
view. A reconnect or `board.updated` event refetches the session snapshot so
round changes and terminal states appear without a manual reload.

A completed Review result displays its final draft, failures, holder and rounds
used, with open disagreements, accepted risks and other suggestions or resolved
comments separated. Each comment shows its author, classification, round,
replies and any decision actor and round. A result without Review data and
without a `kind` remains an Ideas result. Result rendering works with either
result capability, and a completed result remains reusable as a project
attachment for later runs.

## Debate runs

Servers that advertise `scenario-runs-debate` alongside `scenario-runs-ideas`
and `project-board-runs` add Debate to the board's card types and run picker.
Servers without the capability keep Debate out of card creation, type editing
and the Run picker, including cards that already store the type. The Run
picker requires two to four participants and an integer round limit from 1 to
10, default 3; it omits holder and proposal controls. Launch requires a
nonblank card description, which is the exact brief, and any attached project
result is reference material only.

While a Debate is active, the chat shows the round and limit, phase, settled
and total steps, failures, attributed ideas with revisions and withdrawals,
objections with criteria and exchange history, and committed user input.
Stop remains available throughout. Between nonfinal rounds the run waits with
status running and no active turn, so the composer stays unavailable and
ordinary messages are rejected while the board or server can still release
the session.

During a waiting pause the chat includes an edits section for the next round:
per-idea withdrawal checkboxes with required reasons, ordered constraint and
question rows, and a warning that edits are staged locally and only Continue
saves them. Unsaved edits are not sent by polling, double submission sends one
request, and reloading discards unsaved edits while keeping committed input
from the session snapshot. Continue commits the round and edits together and
refreshes the session, board and result list. A conflict explains that the
round changed and refreshes the view; unavailable and invalid failures stay
local to the form.

A completed Debate result renders in chat and from card history even when the
original chat is unavailable. It shows the stop reason, rounds used, failures,
surviving ideas with their latest text and revision history, unexamined final
additions, withdrawals with actor, round and reason, open disputes linked to
surviving objections, other objection history, and committed user input with
constraints, questions and attributed answers. Completed Debate results remain
selectable as project attachments for later runs.
