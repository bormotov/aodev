# CLI and server configuration

## CLI entry points

- CLI: Python entry points use **Typer**. `aodev-server` exposes the `aodev` console script
  (`aodev = "aodev_server.cli:app"`). Commands: `aodev run PROMPT` for one turn and `aodev chat` for
  one turn per stdin line. `aodev serve` starts the HTTP API server (Starlette + uvicorn) with
  `--host/--port/--config/--db/--log-file/--log-level/--verbose/--conformance`. A nested
  `aodev backends` group provides `backends list` and `backends check ID`. Shared options:
  `--system-prompt`, `--max-steps`, `--backend ID`, `--config PATH`, `--log-file`, `--log-level`,
  `--verbose`, `--show-events`. Replies go to stdout; logs, event display and failure details go to
  stderr. Replies and echoed input keep the terminal's default color; service lines such as event
  display are cyan and failure details are red. Color is applied only to interactive streams and is
  disabled by `NO_COLOR`, so piped or redirected output stays plain. There is no `--color`/`--no-color`
  option. `AODEV_LOG_FILE` and `AODEV_LOG_LEVEL` are the environment fallbacks.

- Session commands: `aodev run`/`aodev chat` continue a session with `--session ID` (unique prefix
  allowed) or `--last`, and `--title` names a new session; `--system-prompt` is rejected when
  continuing. The default maximum is 100 backend calls per turn; when continuing, the current agent
  settings are used unless `--max-steps` is supplied for a turn. `aodev sessions {list,show,rename,delete,export}` manage sessions; `show --reasoning` reveals
  reasoning and `show --full` includes generation details. Text and Markdown views label every
  message with its author: a known participant label (currently the agent's name) or `kind:id` as
  the fallback, and a tool result keeps its `(reply to <call id>)` reference alongside its label.
  JSON views and exports carry each message's full `author`. JSON exports preserve typed parts and
  Markdown exports include quoted reasoning. `aodev db info`
  reports session database details. `--ephemeral` selects the in-memory session store and stub
  memory and leaves the persistent databases untouched.

## Configuration layers

- Configuration layers apply in order: code defaults, the platform user-config `aodev.toml`, each
  repeatable `--config PATH` file from left to right, `AODEV_*` environment overrides, then CLI
  options. The data directory comes from `--data-dir`, `AODEV_DATA_DIR`, or the platform user-data
  directory. The managed config defaults to the platform user-config directory; when `--data-dir` or
  `AODEV_DATA_DIR` is supplied, config and databases use that unified directory. The default session
  database is `aodev.db` and the default memory database is `memory.db`. See
  `docs/data-directories.md` for platform paths and migration details.
  Regular aodev serve validates and saves file-layer settings to the managed TOML with numbered
  prior-version backups (ten retained); an identical restart writes nothing. Use --config-no-save for
  one-off inputs. Conformance mode and the read-only CLI paths (run, chat, sessions, ...) resolve
  without saving, seeding or rotating backups. Current-directory aodev.toml discovery and
  AODEV_CONFIG are retired.

## Backends and credentials

- Backend configuration: backends are named resources defined in layered TOML files. Each
  [[backends]] entry carries an opaque `id`,
  a `kind` (`stub`, `ollama`, `llamacpp`, `apple-fm`, `reflection`, `openrouter` or `opencode`), an optional per-ID boolean `enabled` (defaults to true;
  managed changes apply after restart), and kind-specific parameters. A disabled backend remains
  discoverable but skips provider initialization and reports unavailable. Secrets can be referenced
  by environment variable name (`api_key_env`). Reflection, OpenRouter and OpenCode also accept a direct
  `api_key` in TOML or through the write-only managed configuration operation. The Reflection
  System editor uses that operation. Direct keys are stored in the managed file when saved there.
  Config responses and audit records mask the key. The built-in `stub` remains the default selection.
  See `docs/aodev.example.toml`.
  Enabled Reflection, OpenRouter and OpenCode entries require a nonblank key. A direct key takes precedence
  over the named environment variable. All three kinds accept an optional `model` and positive finite
  `connect_timeout` and `read_timeout`. OpenCode also accepts a `base_url` defaulting to
  `https://opencode.ai/inference` and forwards the turn's conversation identifier as the
  `x-opencode-session` header. Startup makes no requests to these providers. OpenRouter's
  catalog exposes exact model IDs, and its readiness check verifies the key and configured default
  without generating. Tool-enabled agents need a tool-capable OpenRouter model. Regular servers
  advertise `openrouter-backend` even when no OpenRouter entry is configured.
  Catalog backends (Ollama, Reflection, OpenRouter, OpenCode) support model discovery without a default: an unset
  `model` means no backend default is set, readiness reports `ok: false` with guidance rather than a
  provider failure, and an agent or standalone turn can still select a catalog model explicitly. A
  standalone turn without an effective model fails with `model_required`, naming the backend option to
  set (`model` for catalog backends; `model_path` or `model` for llama.cpp). Apple Foundation Models and
  stub use their own model and never require a configured `model`.

- `llama-cpp-python` is a required dependency of `aodev-inference`, installed by default with
  `uv sync`. It is imported lazily, only when a `llamacpp` backend is created.
- Backend capabilities and error policy: every `InferenceBackend` declares a `Capabilities`
  value (`tool_mode` = none/client/native, `stateful`, `reports_usage`). The loop rejects a
  tool-mode `none` backend that is advertised tools with `BackendErrorKind.REJECTED` before
  generation. Backend errors carry one of `unavailable`, `timeout`, `model_not_found`,
  `rejected`, `server_error`, `bad_response`, `load_failed`, `context_length_exceeded`,
  `rate_limited`, `refused` or `unsupported_language`; `rate_limited`, `refused` and
  `unsupported_language` are generic additive kinds. Client-mode tool errors are returned to the
  model as `[tool error]` tool results and do not fail the turn; `tool_error` remains a historical
  failed-turn reason for turns recorded by earlier releases. Backend errors are reported as
  `backend_error` with the error's kind. Message, prompt and tool-argument text is `DEBUG`-only in
  logs.

## Unknown options and startup seeds

- Tolerated unknown data and startup seeds: a file entry whose kind is unregistered, or that carries an
  option its kind does not recognize, stays inert. The raw data survives in file layers and managed
  writes, one safe warning per source entry names only the source, id and offending identifier, and the
  entry never reaches the runtime registry, backend selection or System option rows; PATCH edits
  targeting it are rejected. Regular serve with saving enabled appends, under the managed lock before
  validation and publication, one disabled seed (id = the kind string, `enabled = false`, kind defaults
  only) for every registered kind that no file-layer entry carries, counting disabled and inert
  entries as represented. The seed is visible in that process (System rows with source `default`, a
  disabled runtime state, no provider initialized and no credentials required) and reports the managed
  source once a restart reads it back from the file; an identical restart creates no write or backup.
  Enable a seed through the normal managed PATCH (plus any required settings) and restart; it stays
  disabled until then, and removing the only entry of a seedable kind re-seeds it at the next saving
  startup. Before downgrading to a binary that rejects a persisted kind or option, remove the
  incompatible entries or restore a compatible numbered backup, accounting for edits made after it.

## HTTP access and authentication

- HTTP server configuration: the `[server]` table in the config file (overridable via CLI options or
  `AODEV_SERVER_*` environment variables) sets `host`, `port`, `token_env`, `cors_origins`,
  `event_retention_seconds`, `max_retained_turns`, `max_events_per_turn`, `max_request_bytes`,
  `cancel_wait_seconds`, `shutdown_grace_seconds`, `web_palette` (`blue`, `brown` or `sand`, default
  `blue`, also `AODEV_SERVER_WEB_PALETTE`), `mcp_enabled` (default `true`, also
  `AODEV_MCP_ENABLED`) and optional `web_dir` (also `--web-dir` or
  `AODEV_SERVER_WEB_DIR`), which serves a built UI from `/`. `mcp_enabled` exposes operator-managed
  MCP connections and is editable in **System → Server**; changes apply after restart. The default bind is loopback (`127.0.0.1`);
  bearer auth is enabled by default. The environment variable named by `token_env` takes precedence
  over the private `.token` file beside the database. `aodev token` prints the credential,
  `--url` prints the login URL, and `--rotate` replaces a file token without a restart.
  `aodev serve --open` opens the login URL after startup. `--no-auth` and `--conformance` require
  a loopback bind. Loopback requests accept loopback Host values plus `allowed_hosts`. Public
  operations and static assets are accessible without a token. CORS is opt-in via `cors_origins`.

## Inventory and configuration sources

- System inventory: the authenticated `GET /v1/inventory` operation reports the running storage
  type and path, memory implementation, configured backends, registered tools with availability,
  and a sanitized startup configuration snapshot (secrets redacted, environment variable names
  preserved). It is advertised as the `system-inventory` capability in `GET /v1/info` and requires
  a bearer token when authentication is enabled. The configuration file is captured once at startup
  and never reread on refresh.
- System configuration: the authenticated `GET /v1/system/config` operation returns effective
  startup values under their configuration-file key paths (key segments as arrays, backend options
  carry a separate `backend_id`), per-option winning sources (`default`, `managed`, `config:<path>`,
  `env`, `cli`), the managed file path, and optional component runtime metadata for components
  disabled by a startup check (safe reasons only). `GET /v1/system/config/sources` reports the
  startup layers from lowest to highest priority with their locations and whether startup read or
  applied them; a missing managed file appears with its intended path and an unread status. Both
  operations mask secrets before transmission (credential-bearing URLs are redacted, environment
  reference names are preserved, unclassified values are withheld) and serve effective configuration
  and source history captured during startup. They are
  advertised as the `system-configuration` capability in `GET /v1/info`, require a bearer token
  when authentication is enabled, and are omitted (404) when no startup snapshot is supplied.

## Managed edits

- Managed configuration editing: regular servers advertise `system-configuration-write`.
  `GET /v1/system/config` includes a strong managed revision ETag and pending values alongside the
  startup snapshot. Authenticated `PATCH /v1/system/config` requires that revision in `If-Match`.
  It atomically stages recognized options and treats null as removal. Running values change at
  restart under normal precedence. Existing unknown file keys are preserved and masked.
  `--config-no-save` allows reads and returns `403 config_read_only` for PATCH.
  INFO audit records include sanitized option changes and the persistence and backup outcome.
