# Agent, Skill and project resources

## Agents and workspace scope

- Agent HTTP API: the authenticated `POST /v2/agents`, `GET /v1/agents`, `GET /v1/agents/{agent_id}`,
  `PATCH /v2/agents/{agent_id}` and `POST /v1/agents/{agent_id}/archive` operations manage durable agent
  records with a paginated list, merge patch and idempotent archive; archived records remain readable.
  `createSession` accepts `agent_id` for creation by reference alongside the deprecated inline form;
  sessions retain the agent reference and reads resolve its current configuration. Turns resolve settings
  once at start, so agent and Skill edits apply to existing sessions on the next turn. Inline settings
  persist to a durable agent for compatibility. The default maximum is 100 backend calls per turn.
  These are advertised as the `agents` capability in
  `GET /v1/info` when the store supports them, and require a bearer token when authentication is enabled.
  The `agent-scope` capability adds a nullable Agent `workspace_id` and Info `active_workspace_id`.
  Global agents use null. Lists and new sessions by reference include global agents and agents in the
  active workspace. Scope edits preserve existing chat references and history.
  The `memory-permissions-v2` capability selects these versioned Agent writes
  and `POST /v2/roles` and `PATCH /v2/roles/{role_id}` for Role writes.
  The v1 write paths return `410 memory_permissions_version_retired` after authorization.
  Successful creates return the v1 resource URL in `Location`.

## System information tools

- Regular Python servers with system inspection advertise `agent-system-information`.
  With `agent-roles`, use `settings.overrides.system_information` and
  `settings.overrides.change_plans` to control inspection and proposal submission independently.
  An explicit boolean pins the setting. A null leaf in a merge patch removes that pin.
  The release default for proposal permission is false. Layered reads include the applicable
  defaults, role and effective values. Legacy Agent requests continue to accept the optional
  strict boolean `system_information_enabled`.
  Eligible regular turns can use the read-only `system_describe`, `system_list`, `system_get`, and
  `system_self` tools. Kinds are canonical singular identifiers with plural aliases; `system_list`
  and `system_get` take a `kind`, with per-kind filters and `include` values declared in the part
  catalog (`aodev_server.system_parts`). See [the tool surface guide](tool-surface.md).
  CLI, conformance, and non-tool-calling turns never receive them. Inspection reads global state
  plus at most the session's eligible workspace and active project: Agents, workspaces, projects,
  Skills (origin, effective visibility, availability), integrations, capabilities, backends, live
  model catalogs on explicit request, effective startup configuration with edit locations, and
  aggregate contextual memory counts. Project sessions derive workspace ownership from the stored
  project; missing projects or unavailable workspaces fall back to global-only. Unsafe credential
  fields, unknown options, foreign roots, provider diagnostics, secrets and
  signed URL parameters never enter results. Outputs are allowlisted, escaped prompt-data blocks
  bounded to 8 KiB, with authenticated cursors bound to scope, Agent, tool, query and text version.
  Historical system information results are replaced by a fixed placeholder when replaying turns.
  Use `system_list` with kind `config` for sanitized running values and separate staged values.
  Use `system_get` with kind `role` to see its explicit choices and scoped assignments,
  or with kind `agent` to see which layer supplies each effective value. Use `system_self` for the
  actual backend, limits and filtered tool list for the current turn.
  Eligible agents can submit proposals with `submit_change_plan`. The bound human reviews
  and decides on the stored plan. See the [change plan workflow](workspace-tools.md).
  `aodev-devtools api gen-system-info` generates the installed description.
  `just api-lint` checks it against the HTTP contract, managed option definitions and catalog policies.

## Managed Skills

- Skill HTTP API: servers advertising `skills` expose authenticated create, read, paginated list,
  merge patch and delete operations under `/v1/skills`. With `skill-references`, Agent writes accept
  ordered `skill_refs` and reads include them alongside the managed `skill_ids` projection. Legacy
  `skill_ids` writes edit the managed subset. Full session responses expose current managed
  values under `agent.skills`. Managed Skill
  names are globally unique and case-sensitive after `str.strip()` of leading and trailing
  whitespace. Existing duplicate records remain editable when their comparison name is retained.
  Unknown Skills use `skill_not_found` (404), name conflicts use `skill_name_conflict` (409), and
  deletion while attached to any agent, including archived agents, uses `skill_in_use` (409).

## Disk discovery and built-in Skills

- Disk Skills: projectless CLI and server sessions use the configured workspace as their default
  Skill context. Internal callers can register a project in a known workspace and associate it with
  a session at creation. Relative project directories resolve from the owning workspace. Each
  turn reads the session's stored project reference and checks that its directory still resolves
  inside that workspace. A directoryless or unavailable project falls back to its workspace and
  global Skills. If the owning workspace is unavailable, only global Skills are eligible.
  The working directory has no role in selecting the project. Discovery reads root-level
  `*.md` files and nested `SKILL.md` packages from `.claude/skills`, `.agents/skills` and
  `.opencode/skills`. Hidden entries, `node_modules`, paths escaping the selected root, and content
  inside a discovered Skill package are skipped. Valid UTF-8 Markdown may start with YAML
  frontmatter containing `name` and `description`; missing metadata falls back to the file or
  package name and an empty description. The current directory trust policy allows explicitly
  selected workspace and project roots. Disk Skills are read live and read-only. Among attached
  definitions of the same name, the active project takes precedence over the active workspace,
  followed by managed global definitions. Legacy name selectors retain implicit shadowing.
  Configured `[disk_skills] built_in_roots` are ordered absolute application-owned roots, defaulting
  to the installed server's `built_in_skills` directory; an explicit empty list disables them.
  Built-in sources use the same Markdown layouts and safety checks, remain read-only, and are
  available in every session. Attached Skill precedence is project, workspace, managed global,
  then built-in. Their stable qualified reference is `/!/<encoded-name>` and they never enter
  managed Skill CRUD or installation targets. The disk and contextual Skill catalogs include
  built-in entries only when clients request `include_built_in=true`; the WebUI requests them when
  `built-in-skills` is advertised. The startup catalog refreshes after restart, while turns read
  current installed content live. Regular turns with callable memory tools offer the bundled
  `using-memory` Skill on demand without a saved attachment. Regular HTTP turns with a resumable
  `ask_user` path offer `asking-the-user` the same way. Effective same-name Skills keep their
  precedence. Lifecycle memory saves use the originating turn's guide when its origin is built-in.
  The regular server's optional `[disk_skills] workspace_roots` and `project_roots` arrays add
  absolute roots to the startup read-only catalog. Project paths use the deepest configured
  workspace root that contains the project. Eligible directories of stored projects are also
  cataloged with their recorded workspace and project IDs; a project stores at most one durable
  alias for a matching legacy configured scope. Live turns still use the active session scope, and
  missing or inaccessible catalog locations are logged and skipped.

## Skill installation

- Skill link installation: regular Python servers advertise `skill-installation` when the managed
  Skill store is available. The authenticated target operation offers the system store and, when
  the active configured workspace is writable, that workspace by opaque ID. Preview a public
  GitHub repository, folder or Markdown Skill link before confirmation; imports are pinned to a
  commit, contain at most 64 UTF-8 text files and 2 MiB total (256 KiB per file), and exclude
  scripts, binaries, links and unsupported files with warnings. Workspace imports publish packages
  below `.agents/skills`; project roots and catalog-only roots are never install targets.

## Projects and Kanban

- Project HTTP API: regular servers with an active workspace and a project management store
  advertise `projects` and its workspace ID in `GET /v1/info`. Authenticated operations at
  `/v1/workspaces/{workspace_id}/projects` manage records in the active workspace. Project
  directories are nullable and workspace-relative on the wire. Names are trimmed and compared
  case-sensitively within the workspace. Projects with sessions cannot be deleted.
- Project boards: servers with active workspace project routes and durable board storage advertise
  `project-kanban-board`. The project PATCH updates `board_enabled` atomically with project edits.
  Tool-capable project turns use the stored session project and recheck board access on every board
  tool call. The bundled board Skills are offered on demand when their tools are available.

## Session panel

- Session panel: servers whose store supports panel state and board events advertise
  `session-panel`. `Session` carries `panel` with boolean `open` and a nullable opaque `tab`;
  `updateSession` accepts the same strict object. New and upgraded sessions start closed with no
  tab, and closing keeps the selected tab. Every successful board mutation records one durable
  project-scoped event, delivered through the session event stream as `board.updated` with the
  receiving `session_id` and `project_id`, ordered with other session events and replayable after
  `Last-Event-ID`. The WebUI session page offers a panel control only when the capability is
  advertised and at least one tab is available.

## OpenSpec projects

- OpenSpec projects: regular servers with project routes and an injected OpenSpec probe advertise
  `openspec`. `Project` carries `openspec_enabled` (default false, including upgraded projects) and
  the project merge patch accepts it. Enabling requires a resolved project directory containing an
  `openspec` directory and runs `openspec version --json` once through the bounded probe; the
  supported range is advertised by reads. Enabling and disabling record one durable
  `openspec.updated` event in the same transaction as the flag. Turns in enabled projects also
  compare a bounded tree fingerprint after each `tool.returned` event and record one event when it
  changed. The event carries the receiving `session_id` and `project_id`, order with other session
  events and replay after `Last-Event-ID`. Reads under the project's `/openspec` URL use only the
  project's own tree, ignore store declarations and symbolic links, bound their size, and expose
  state, a change, artifact text, delta specs, and the archive. Problem codes are
  `openspec_unavailable`, `openspec_change_not_found`, `openspec_file_not_found`,
  `openspec_cli_unavailable` and `openspec_version_unsupported`. The probe is part of the server
  runtime and needs no configuration.
