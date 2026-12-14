# WebUI behaviour

## Visual review

- `just web-shots` writes deterministic review screenshots (conversation, chat commands, empty chat, System with
  its configuration snapshot, the Backends list, a selected backend, the Integrations catalog and a
  selected integration, narrow viewport, Projects list and detail, project boards, Skills management, Agent selection and current attached
  Skill bodies across blue, brown and sand palettes in both themes) to the
  git-ignored `web/screenshots/`. It serves
  the built UI over fixed API fixtures with a fixed browser clock, locale and time zone so the
  images are reproducible. Use it for visual review; see [the WebUI guidelines](ui-guidelines.md).

## Sign-in and navigation

- The UI consumes `#token=` login links before hash routing, persists the server URL and token in
  local storage, and verifies credentials with a protected request. A 401 returns to sign-in;
  sign-out clears stored credentials. `aodev token --url` prints a login link and `--rotate`
  rotates a file token. Unknown routes and missing sessions have separate not-found views.

## Sidebar sessions

- Sidebar sessions are grouped by stored project via
  `web/src/features/sessions/groupSessionsByProject.ts`: every project in the active workspace appears
  in server order, projectless sessions follow in a final No project section, and each project
  heading offers a plus action to create a session there through `#/new/<project-id>`. Filtering
  searches only already-loaded pages and says so; it is not server-side search. Local calendar date
  buckets remain only in compact last-activity labels. Keep paging, rename and delete working
  alongside them. The expanded desktop sidebar is resizable through its separator, with a 260-pixel
  default, 220–420 pixel bounds and a width remembered under `aodev.sidebarWidth`; Home or a
  double-click restores the default, and the control is hidden while collapsed or in the narrow
  drawer.

## Capability gates

- When the server advertises `agents`, the sidebar exposes Agents and New chat. New chat selects an
  active agent by ID and remembers the last successful choice per API base URL. Conversation identity
  and current settings come from the session response, not a fresh client-side agent lookup.
  Agents uses the same list-and-detail catalog as System Backends and Integrations: `#/agents` lists
  eligible agents, `#/agents/<id>` selects one, and the panes keep an independent width preference,
  local filtering over loaded pages and the existing create, edit and archive flows.
- When the server advertises `skills`, the sidebar exposes Skills at `#/skills`. Direct navigation
  without that capability shows an unavailable state inside the authenticated shell and makes no
  Skill requests; session-resolved Skills already supplied by the server remain viewable independently of this capability.
- When the server advertises `projects` and reports an active workspace, the sidebar exposes
  Projects at `#/projects` for paginated listing, creation, editing and confirmed deletion.
  Project directories are optional and workspace-relative. Direct navigation without support shows
  an unavailable state inside the shell and makes no project requests.

## Settings relationship map

| Relationship | Where it is set or assigned | Where it appears in reverse |
| --- | --- | --- |
| Agent selects an executor | Agent settings, Delegation | Executor's agent settings, Agents selecting this executor |
| Agent selects a backend | Agent settings, Backend | System → Backends, Agents selecting this backend |
| Agent selects an integration | Agent settings, Integrations | System → Integrations, Agents selecting this integration |
| Agent directly attaches a managed Skill | Agent settings, Skills | Managed Skill settings, Agents directly attaching this Skill |
| Integration references a managed Skill | System → Integrations, saved Markdown instructions | Managed Skill settings, Integrations referencing this Skill |
| Session belongs to a project | New chat, Project selection or the project’s new-chat action | Project settings, Project sessions |
| Disk Skill belongs to a project | Skill file in a stored project's configured directory | Project settings, Project Skills |
| Session uses an agent | New chat, Agent selection | Agent settings, Chats affected by these settings. The summary uses a 24-hour cutoff, shows up to five recent titles, and counts the remaining chats. |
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
