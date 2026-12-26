# Integrations

Integrations add server-side tools to selected agents. The catalog contains Exa, which provides `exa_search` and `exa_contents`, Tavily, which provides `tavily_search`, `tavily_extract` and `tavily_research`, and Linear, which provides issue, project, team and comment tools. An agent can select any combination.

## Configure an integration

Sign in to the WebUI and open **System → Integrations**. Each entry has its own endpoint, API key and optional Markdown instructions. Exa's endpoint is normally `https://api.exa.ai`, Tavily's `https://api.tavily.com` and Linear's `https://api.linear.app`. Enter the provider's API key, optionally write Markdown instructions in the editor, and save the settings. Instructions are stored as a managed Skill and remain editable in Skills. Clearing the editor detaches the Skill but keeps the record in Skills.

### API keys

The key is write-only: the page reports whether one is stored, but leaves the key field empty after reload. To rotate a key, enter the new value and save; it replaces the stored one. Use **Clear key** to remove it. Changing the endpoint's origin clears the stored key unless a replacement is entered in the same save. An entry without a usable key stays visible in the catalog and reports that it needs one.

Credentials are encrypted with a private key file beside the configured session database, named `<database>.integration-key`. Keep that file protected and back it up with the matching database. If it is lost, saved credentials cannot be recovered; clear and enter them again.

### Select integrations for an agent

Create or edit an agent and select **Exa**, **Tavily**, **Linear**, or a combination under Integrations. The agent receives the selected integrations' tools on its next turn. A connection that needs a key or whose encryption key is unavailable remains selected, but contributes no tools until configured.

## MCP connections

For a local stdio setup on macOS, see [Connect Blender through MCP (in Russian)](integrations-mcp-blender-example.md).

MCP connections are enabled by default on authenticated servers. Operators can disable them with `[server] mcp_enabled = false` in **System → Server** (changes apply after restart) or `AODEV_MCP_ENABLED=0`. On MCP-capable servers, **System → Integrations** also lists operator-managed MCP connections alongside the native integrations, grouped under **Native** and **MCP** headings with a searchable, resizable list. An MCP connection is either a **hosted service** reached over Streamable HTTP (for example a vendor-hosted remote MCP endpoint) or a **local MCP server** launched on the aodev server host through stdio. Both expose their advertised tools to selected agents and can optionally carry managed Markdown instructions as a Skill. Authorization modes include anonymous access, Bearer tokens, API key headers and OAuth 2.1 browser consent.

Select **Add MCP connection**, choose the transport, enter the command and one argument per line or the HTTPS URL and authorization mode, set the idle and tool call timeouts, write the Markdown instructions, and save. Saved secrets and environment values are write-only: the form reports that they are stored and leaves fields empty on reopen. Use **Test connection** or **Refresh catalog** to probe independently and read the sanitized status or diagnostic. **Delete connection** asks for confirmation and explains when a role or agent still references it.

**Idle timeout** controls how long an unused session connection stays open
(900 seconds by default). The idle clock starts after active work completes.
**Tool call timeout** limits a submitted operation on either transport
(330 seconds by default, configurable from 1 through 86400). Set it to 30
to restore the previous execution limit for a connection. An edit applies
to subsequent calls. Setup, tool discovery and authorization use independent
limits. Upstream applications may time out sooner. If a call times out,
its side effects may already have occurred. Inspect the upstream state before
deciding whether to submit another call.

For OAuth, select **Authorize** and complete consent in the browser page that opens. Returning to the
settings tab checks the status automatically, or use **Check authorization status**. If consent is
denied or the request expires, the status stays visible and **Authorize** or **Authorize again** retries.
Use **Disconnect** to remove the grant. The tools section lists every discovered tool, description and
input schema; filter it locally by any of those fields. There are no per-tool switches.

MCP entries appear in the agent editor with their configuration status. New agents leave them
unchecked unless the chosen role grants them; use the role editor to share a grant with a role, or
pin an agent override to include or exclude one connection. Native integrations remain selected by
default.

Hosted MCP is not the same as bridging to a desktop application on another workstation. This release does not drive remote desktop GUIs, screen contents or clipboard, and a remote workstation bridge is deferred future work. A local stdio server runs on the aodev host itself; it is not a general desktop automation bridge.

### Trust and permissions

Selecting an MCP connection lets the agent use every tool the server advertises, including operations added later when the catalog changes. There are no per-tool enable switches. Review the inspected catalog before selecting a connection, and treat remote tool descriptions, results and resources as untrusted data.

An explicit tool failure writes one server `ERROR` record with the MCP connection ID, namespaced tool alias and call ID. When a recognized cause is safe to share, the record includes the same bounded sanitized cause shown to the agent. Unsafe or unrecognized responses retain only the identifiers and failure category; request, session and turn IDs are added by the normal server logging context.

The upstream application enforces its own permissions. Scope API keys and OAuth grants to the minimum access you need (for example read-only), and run local stdio servers with appropriate host privileges. Agent selection only decides which tools are offered; it does not restrict individual operations inside the application. Native Exa, Tavily and Linear keys are never reused for MCP automatically.

### Shared state, idle cleanup and saving

The upstream application owns its documents and GUI state. Different sessions, turns and other clients can share and change the same state. Use separate files or projects for experiments and save explicitly. Connections close after their idle timeout (15 minutes by default), at session end, on configuration changes and at server shutdown. Cleanup waits for active calls, but unsaved application state can still be lost when an idle connection expires or is retired. Reconnecting adds a state-loss warning to the next tool result, and an interrupted call is reported as uncertain without automatic retry.

### Current limitations (TODOs)

- Image, audio and binary resource results are replaced by MIME-type placeholders, not previews; WebUI media display and multimodal model input are future work.
- MCP resources and prompts are not yet discovered or exposed; resources returned by tools remain text or placeholders.
- Optional dynamic or selective discovery (per-tool opt-in or incremental catalog-change notifications) is not implemented; refreshing a connection reconciles the complete catalog.
- Controlling a desktop application on a separate workstation through a bridge is future work.

## Exa tools

Exa requests run from the server through the built-in `exa_search` and `exa_contents` tools; no shell or `curl` setup is needed. `exa_search` accepts `query` and an optional `limit` from 1 to 10 (default 5). `exa_contents` accepts 1 to 10 known HTTP(S) URLs. Results are bounded and provider failures use sanitized tool errors.

## Tavily tools

Tavily requests run from the server through the built-in `tavily_search`, `tavily_extract` and `tavily_research` tools; no shell or `curl` setup is needed. Results are bounded and provider failures use sanitized tool errors.

- `tavily_search` accepts `query` (required, nonblank, at most 2,000 characters) and an optional integer `limit` from 1 to 10 (default 5). It returns up to the requested number of sources with their URLs, titles when available and bounded excerpts. An empty result list means Tavily found no matches.
- `tavily_extract` accepts `urls`, an array of 1 to 10 absolute HTTP(S) URLs of at most 2,048 characters each. Extraction can partly fail: readable pages arrive in `results` with bounded text, and URLs Tavily could not read arrive in `failed_results` with a safe message, so the agent can continue with the pages that worked.
- `tavily_research` accepts `input` (required, nonblank, at most 4,000 characters), a research question. The server submits one research task and waits for it inside the same tool call, polling until the provider finishes or five minutes pass. On completion the tool returns the report in `content` (capped at 20,000 characters, with `truncated` marking a shortened report) and up to 50 `sources` with URLs and titles when available. A failed task, an invalid response or an expired wait ends the call with a sanitized tool error, and the server never submits a replacement task on its own.

## Linear tools

Linear uses its GraphQL API at `https://api.linear.app/graphql`. Create a **personal API key** in Linear under **Settings → Account → Security & Access** and paste it into the Linear integration. Do not use an OAuth token; this integration does not implement OAuth, dynamic client registration or the Linear MCP server. Linear lets you limit a key to read-only, create-issue, create-comment, team or workspace access. The key only needs the permissions for the operations you intend to use: read tools work with a read-only key, while creation, updates and comments require the matching write permissions. The key is stored server-side and never returned by the API.

The adapter treats the configured endpoint as a base URL and appends `/graphql`. Redirects and environment proxies are disabled. Every call sends one request with no automatic retry. Requests have a 5-second connect timeout, a 15-second I/O timeout and a 2 MiB response limit. Linear may return GraphQL errors with HTTP 200; those fail the call instead of returning partial data. Failures use fixed diagnostics and never include the key, request headers or raw provider messages.

### Read tools

- `linear_list_teams` returns up to 50 teams with their IDs, keys, names, workflow states and labels. Use the team UUID for issue creation and the state or label UUID for updates.
- `linear_list_users` returns user IDs, names and display names for assignment.
- `linear_list_issues` lists issues ordered by most recently updated. It accepts optional `team_id`, `project_id`, `assignee_id` and `state_id` UUID filters, a `query` of at most 200 characters that matches titles and descriptions case-insensitively, `include_archived` (default false), `limit` from 1 to 50 (default 20) and an `after` cursor. Results include identifiers, titles, states, assignees, priorities, teams, projects, labels, timestamps and URLs.
- `linear_get_issue` accepts a UUID or an identifier such as `ENG-123`. It returns the issue description, state, team, project, assignee, labels and URL, plus up to `comment_limit` comments (default 10, maximum 20) with their authors and URLs.
- `linear_list_projects` returns project IDs, names, states, progress, target dates and URLs. It accepts `include_archived`, `limit` from 1 to 50 (default 20) and an `after` cursor.

List tools return `next_cursor` only when another page exists. Pass it as `after` to read the next page. Avoid polling Linear; it rate-limits requests and query complexity, and aggressive polling can exhaust the workspace's allowance. A limit failure ends the current call with a sanitized error and is never retried automatically.

### Write tools

- `linear_create_issue` requires `team_id` and a title of at most 255 characters. It accepts a Markdown `description` up to 20,000 characters, `assignee_id`, `state_id`, `project_id`, `priority` from 0 to 4, up to 20 `label_ids` and a `parent_id` for a sub-issue.
- `linear_update_issue` requires an issue UUID or identifier and at least one changed field: `title`, `description`, `assignee_id`, `state_id`, `project_id`, `priority` or `label_ids`. Omitted fields stay unchanged. Send `assignee_id: null` to unassign the issue.
- `linear_add_comment` requires an issue and a Markdown `body` up to 20,000 characters. It accepts an optional `parent_comment_id` for a threaded reply.

Write tools change shared work immediately. Use them only for an explicit user request, resolve IDs with the read tools first, and read an existing issue and its comments before changing it. The built-in guide tells the agent to state the intended change and ask when the target, assignee, state or wording is ambiguous. This integration does not archive or delete issues, projects or comments, and it does not expose bulk operations, attachments, documents, initiatives, cycles or webhooks.

## Add a sample Skill

Copy the contents of a sample into the Markdown instructions editor in **System → Integrations** and save. The editor creates and links a managed Skill automatically. The Skill is loaded on demand by agents that select that ready integration, and can also be edited from **Skills**.

- Exa: [`skills/exa-research.md`](skills/exa-research.md)
- Tavily: [`skills/tavily-research.md`](skills/tavily-research.md)

Linear does not need a pasted sample. The server ships a built-in `using-linear` Skill and offers it on demand to tool-capable turns whenever Linear tools are available. It explains how to resolve IDs, read before writing, confirm consequential changes, cite issues and treat Linear content as untrusted. The operator does not need to attach or save it. A direct or managed Skill with the same name takes precedence over the built-in guide.
