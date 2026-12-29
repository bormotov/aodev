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
- Project board runs: servers that also support agent sessions and group chats advertise
  `project-board-runs`. Cards default to `task` and accept `task`, `bug`, `feature`,
  `improvement`, `ideas` when scenario-runs-ideas is also available, `review` when
  scenario-runs-review is also available, or `debate` when scenario-runs-debate is also
  available at creation or through card PATCH. An authenticated human can POST a run with a launch ID, the
  expected current type and one agent or two to four named agent memberships. The server reads the
  card description and project, rejects disabled boards, blank descriptions and stale type choices,
  then atomically creates a fresh session, its initial user message and turn, history link and one
  `board.updated` event. The description is sent unchanged. Agent board tools cannot start runs.
  Repeating the same launch ID and input returns its original session link; reusing the ID with
  different input returns a conflict. History is newest first and records each launch's type and
  session availability. Deleting a session leaves an unavailable history link; disabling and
  re-enabling a board preserves history. Each launch captures fresh memberships, so later card type
  edits or launches do not alter existing chats. Dispatch starts after the admission transaction
  commits, and later inference failures remain visible in the linked session.
- Ideas scenario runs: servers with the complete Ideas execution and result store advertise
  `scenario-runs-ideas` together with `project-board-runs`. Cards may use `ideas`, which requires
  two to four memberships at launch. `max_proposals` is an Ideas-only integer from 1 to 10 and
  defaults to 3. An optional `input_result_id` attaches a completed document from the same project
  as separate input. Ideas runs expose durable phase progress on Session and retain completed,
  failed or cancelled status in card history. Published documents are immutable, remain available
  after their source chat is deleted, and are removed with the project. The project `/board/results`
  collection and `/board/results/{result_id}` detail routes expose completed documents after an
  access check; foreign and unavailable references have the same error response. Intermediate
  proposals, group assignments and ballots are private. See `scenario-runs-ideas` in the OpenAPI
  contract for the result document fields.
- Review scenario runs: servers with the complete Ideas, Review and result store advertise
  `scenario-runs-review` alongside `scenario-runs-ideas` and `project-board-runs`. Review cards
  launch two to four memberships with `holder_index` selecting the single draft holder by
  roster position and optional `max_rounds` from 1 to 10 (default 3). The description is draft
  zero and any attached result is separate reference material. Reviewers comment on the draft,
  the holder revises and answers each comment, and each author membership decides its own open
  blockers. Rounds repeat automatically while blockers remain and the limit permits. A human
  can close an open blocker as accepted risk through the project board close operation; chat
  exposes progress, validated threads, replies, failures and Stop throughout. Stop or restart
  terminates the run without publishing. Completed documents are immutable `review` results
  with open disagreements separated from accepted risks and remain available for later
  attachment after source chat deletion.
- Debate scenario runs: servers with the complete Debate execution and result store
  advertise `scenario-runs-debate` alongside `scenario-runs-ideas` and `project-board-runs`.
  Debate cards launch two to four memberships with optional `max_rounds` from 1 to 10
  (default 3) and reject holder and proposal settings. Members first propose independent
  ideas, then critique, reply, judge objections and add ideas in ordered phases. After each
  nonfinal round the run waits for an authorized human to continue through the project board
  continuation operation, which commits closures with reasons, appended constraints and
  questions together. The chat remains busy across the pause and Stop or restart releases
  it without publishing. Completed immutable `debate` results keep surviving and withdrawn
  ideas, objections and exchanges, committed user input, failures and the stop reason, and
  remain available for later attachment after source chat deletion.
- Debate HTTP operations: the continuation operation is
  `POST /workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/runs/{launch_id}/debate/continue`.
  It accepts the completed round and arrays of closures, constraints and questions, requires
  a human credential, and returns current scenario progress. Access and scope checks run
  before replay. An identical replay by the same human returns current progress without
  scheduling work or emitting another board event; stale or conflicting edits return
  `409 project_board_debate_conflict`, malformed or inapplicable edits return
  `422 project_board_debate_invalid`, and unavailable boards or runs return
  `404 project_board_debate_not_found`.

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
  `openspec` directory and runs `openspec version --json` once through the bounded probe. Stable
  OpenSpec 2.5.x releases are supported (`>=2.5.0 <2.6.0`), and the checked version and supported
  range are advertised by reads. Upgrading from 1.x requires installing a stable 2.5.x CLI on the
  server PATH; stored opt-in flags and project change files stay in place, so previously enabled
  projects return `openspec_version_unsupported` on a fresh check until the CLI is upgraded.
  Enabling and disabling record one durable `openspec.updated` event in the same transaction as the
  flag. Turns in enabled projects also
  compare a bounded tree fingerprint after each `tool.returned` event and record one event when it
  changed. The event carries the receiving `session_id` and `project_id`, order with other session
  events and replay after `Last-Event-ID`. Reads under the project's `/openspec` URL use only the
  project's own tree, ignore store declarations and symbolic links, bound their size, and expose
  state, a change, artifact text, delta specs, and the archive. Problem codes are
  `openspec_unavailable`, `openspec_change_not_found`, `openspec_file_not_found`,
  `openspec_cli_unavailable` and `openspec_version_unsupported`. The probe is part of the server
  runtime and needs no configuration.

## MCP connections

MCP connections are enabled by default on authenticated servers. Operators can
toggle `[server] mcp_enabled` in **System → Server** (effective after restart) or
set `AODEV_MCP_ENABLED=0` to disable the catalog and routes. The MCP catalog is
available alongside native integrations under `/v1/mcp-integrations`. Register
and inspect connections only with the operator token. Use an argument vector
for stdio and supply credentials through explicit environment entries rather
than command arguments.

Examples of the transport object for a connection are:

```json
{"type":"stdio","command":"/absolute/path/to/mcp-server","args":["--stdio"],"environment":{"APP_TOKEN":"placeholder"}}
```

```json
{"type":"streamable_http","url":"https://mcp.example.test/mcp","auth_mode":"anonymous"}
```

```json
{"type":"streamable_http","url":"https://mcp.example.test/mcp","auth_mode":"bearer","secret":"placeholder"}
```

```json
{"type":"streamable_http","url":"https://mcp.example.test/mcp","auth_mode":"api_key","header_name":"X-API-Key","secret":"placeholder"}
```

```json
{"type":"streamable_http","url":"https://mcp.example.test/mcp","auth_mode":"oauth"}
```

For OAuth, POST to the connection's authorization route, visit the returned
authorization URL and complete the consent flow. The browser must be able
to reach the server's callback URL. Use a stable HTTPS origin for a remote
deployment or the loopback origin for a local authenticated deployment.
Disconnect via DELETE on the authorization route. Existing grants and
credential fields are encrypted in the session database using its separate
`<session-db>.mcp-key`. Maintain the key file with the database on backup
and recovery. Credential values are omitted from connection reads.

HTTPS destinations must resolve to public addresses. Operators can set
`AODEV_MCP_TRUSTED_HOSTS` to a comma-separated list of explicitly trusted
hostnames for local or private test fixtures. Trust is evaluated on each
connection, including OAuth discovery and token requests. HTTP redirects
are rejected. Test and refresh operations establish short-lived connections
and retain the preceding complete snapshot when discovery fails.

### Trust, permissions and shared state

- **Full-catalog trust.** Selecting a connection grants the agent every tool
  the server advertises, including operations added by later catalog
  refreshes. This release has no per-tool enable switches. Review the test and
  inspection catalog before selecting a connection, and treat tool
  descriptions, results and resources as untrusted application data. Native
  integration credentials are never copied into an MCP connection.
- **Application permissions.** aodev does not add an operation-level
  authorization layer in front of the upstream application. A connection acts
  with its stored credentials or the local process's privileges. Scope
  upstream tokens and API keys (for example to read-only access), run stdio
  servers under a restricted account and configure the application itself to
  limit what its tools may read or change. Agent selection controls which
  tools are offered, not what an upstream operation is allowed to do.
- **Shared application state.** State belongs to the upstream application,
  not to an agent session. Independent sessions and turns, and other clients,
  can observe or change the same document or GUI instance between calls. Use
  isolated test files, projects or documents for experiments and save
  explicitly.
- **Idle saving and reconnects.** Session connections are created lazily,
  reused across turns and closed after the configured
  `idle_timeout_seconds` (default 900 seconds), at session end, on
  configuration retirement and at server shutdown. Idle cleanup waits for
  active calls, but expiry or a configuration change can still discard
  unsaved state held by the upstream application. Save before leaving a
  connection idle. Reconnecting prepends a state-loss notice to the next tool
  result or error, and a call interrupted after submission is reported as
  uncertain without automatic retry.
- **Hosted MCP versus desktop bridging.** Streamable HTTP connects to hosted
  remote MCP services over HTTPS. Stdio launches a headless MCP server process
  on the aodev host. Neither path bridges to a desktop GUI application on a
  separate workstation: remote-desktop automation, clipboard or screen
  control for desktop CAD and 3D applications is deferred and not part of
  this connection runtime.
- **Tool aliases and results.** Each remote tool is registered under a stable
  alias with a short deterministic digest of its connection ID and the original
  remote tool name; incompatible or overlong names are sanitized/truncated with
  a short fallback name digest. The original input schema is preserved and
  integration authorship is recorded. Results retain bounded text and structured
  JSON, replace binary media and resources with MIME placeholders and sanitize
  failures.
- **Current limitations (TODOs).** The WebUI does not yet display media
  previews or downloads for placeholders, and binary media is not yet sent to
  the model as multimodal input. MCP resources and prompts are not yet
  discovered or exposed; resources in tool output appear only as text or
  placeholders. Optional dynamic or selective discovery is not implemented:
  catalogs are reconciled by probes, live calls and the next turn with
  full-catalog exposure, and incremental catalog-change subscriptions are not
  available. A remote workstation bridge remains future work.

Connection status values are `untested`, `ready`, `authorization_required` and
`unavailable`. A selected connection whose credentials are missing, expired or
unreadable stays selected in the agent but contributes no tools or Skill until
it is repaired and rediscovered.
