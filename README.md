# aodev

Agent platform exposed as an HTTP API.

## Getting Started

Download `aodev-<version>-py3-none-any.whl` from a GitHub Release and install
it with Python 3.12 or newer. On Linux and macOS:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install ./aodev-<version>-py3-none-any.whl
aodev serve
```

The first regular server start creates the managed config, session database,
memory database, and log in the platform's user directories. On Linux the
defaults are under `~/.config/aodev`, `~/.local/share/aodev`, and
`~/.local/state/aodev`; on macOS they are under
`~/Library/Application Support/aodev` and `~/Library/Logs/aodev`.

The Windows wheel directory resolver maps paths under `%APPDATA%` and
`%LOCALAPPDATA%`, but **Aodev's Windows CLI/server runtime is not implemented
yet**. The PowerShell command below installs the wheel only; it does not mean
that `aodev serve` is supported on Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\aodev-<version>-py3-none-any.whl
```

See [Data directories](docs/data-directories.md) for all platform paths,
overrides, and instructions for existing installations. `aodev serve` serves
the bundled WebUI by default. For Apple Silicon model options, see the
[installation guide](docs/llamacpp-install.md).

Run these workflows from the repository root. For Python, install `uv` and
`just`, then run `just sync`. For the WebUI, also install the Node version in
`web/.node-version` and the pnpm version in `web/package.json`.

## Try the project

```sh
just sync
just up
```

The launcher builds the UI, starts the API and opens a login link. Create a
session and send a message. Use `just up --no-open` to open the printed link
manually. See the [WebUI guide](web/README.md) for launcher and login options.

Regular servers with a configured workspace support durable, opt-in project
boards. The HTTP workflow and project-bound agent tools are documented in
the [API conventions](api/CONVENTIONS.md#project-boards).

## Understand an existing behavior

Start with a concrete example, such as the server information endpoint:

```sh
rg -n 'getInfo|/v1/info' api/ py/packages/server/ web/src/
```

Follow the operation from the contract through the server route and its tests.
See [AGENTS.md](AGENTS.md) for the repository layout.

## Reproduce and diagnose a problem

For a WebUI problem, run `just web-install` on a fresh clone, then `just dev`.
For an API-only problem, run `just serve`. With the server running, check the
API and find its log in the [platform log directory](docs/data-directories.md):

```sh
curl -i http://127.0.0.1:8000/v1/info
```

## Fix a bug

Reproduce the bug and add or update a regression test. For example, for an API
server bug, run:

```sh
uv run pytest py/packages/server/tests/test_api.py
```

Change the code. Rerun the focused test, then run `just py-test` and
`just py-lint`. For a WebUI bug, use `just web-test` and `just web-lint`.

## Add or change behavior

Start an OpenSpec change with `openspec new change my-feature`. Write the
proposal, spec and tasks. If the HTTP API changes, update `api/openapi.yaml`,
the affected schemas and the conformance tests first.

Change the code. For an HTTP API change, regenerate the affected models and
types and verify the contract:

```sh
uv run aodev-devtools api gen-models
just web-gen
just api-lint
just conformance-py
```

Run the checks for the components you changed as described below.

## Product version

The product version is stored in the root `VERSION` file as SemVer
`MAJOR.MINOR.PATCH`. Runtime Python packages, Rust crates and the WebUI share
that version. Run `just version-check` to validate its format and check for
manifest drift. OpenSpec archive work uses the highest change impact to choose
major for breaking behavior, minor for a backward-compatible capability, and
patch for fixes or work without a new public capability.

## Connect to your own environment

The server manages `aodev.toml` in the platform's user configuration directory
by default; session and memory databases use the user data directory, and logs
use the state/log directory. See [Data directories](docs/data-directories.md)
for exact paths and overrides. `--data-dir` or `AODEV_DATA_DIR` selects the
legacy unified directory layout. Seed settings from `docs/aodev.example.toml`
by passing that file explicitly. Configuration layers apply in this order: built-in
defaults, the managed file, repeated --config files from left to right,
environment variables, then command-line options. Backend entries merge by id.

Regular `run`, `chat`, and `serve` use `memory.db` in that data directory
for persistent memory, including when `--db` moves the session database.
Turns only read memory and search within the current workspace, project, agent,
and user context, including system-wide entries. `run --ephemeral`,
`chat --ephemeral`, and `serve --conformance` use deterministic stub memory
and leave the memory database untouched.

Regular aodev serve validates and writes file settings to the managed file.
Changed files are published atomically and the previous ten versions are kept
as numbered backups. It also seeds missing backends: every supported kind that
no file layer represents is appended as a disabled entry whose id is the kind
(for example `id = "openrouter"`, `enabled = false`). The seed is visible in
that run as a disabled backend, needs no credentials, and an identical restart
writes nothing. Use --config-no-save for one-off inputs; it adds no seeds, and
with it, in conformance mode, and on read-only commands such as `run` and
`chat` the managed file and its backups never change. Current-directory
auto-discovery and AODEV_CONFIG are no longer used.

Entries whose kind is unknown, or whose option their kind does not
recognize, are preserved as-is in the files but stay inert: they never enter
the runtime backend list or System option rows, and PATCH edits targeting
them are rejected. Before downgrading to an older binary that rejects a
newer kind or option (including a seed), remove those entries or restore a
numbered backup the older binary accepts.

Authenticated clients can stage managed changes with `PATCH /v1/system/config`.
Send the current `ETag` from GET in `If-Match`. Omit options to keep their
stored values, and send `null` to remove an option from the managed layer.
Running values and their sources are captured at startup. GET reports staged
values separately. The next startup applies normal precedence, so explicit
files, environment variables, and CLI options can override staged values.
Startup can also save explicit file values back into the managed file.

With `--config-no-save`, GET still reports the managed revision and PATCH
returns `403 config_read_only`. Successful edits log each changed option
and the persistence and backup outcome at INFO with sensitive values masked.
Existing unknown file keys and unsupported entries are preserved on disk,
omitted from configuration reads, and kept out of the logs. PATCH accepts
only recognized options: unknown keys, unknown kinds, kind-incompatible
options (including when sent as `null`) and edits targeting an unsupported
entry return `400 validation_error` without changing the file, its revision
or backups, while unrelated edits keep unrecognized stored content intact.

For example, with the ollama backend configured and Ollama running:

```sh
uv run aodev backends list --config aodev.toml
uv run aodev backends check ollama --config aodev.toml
just up --config aodev.toml
```

To use the example for one run without saving it:

```sh
uv run aodev run "hello" --config docs/aodev.example.toml
uv run aodev serve --config docs/aodev.example.toml --config-no-save
```

Select the backend in the WebUI and send a message to verify the connection.

To choose the WebUI chat colors, set `[server].web_palette` to `blue` (default),
`brown` or `sand` in `aodev.toml`. The same setting can be provided as
`AODEV_SERVER_WEB_PALETTE`; the server validates it at startup. The palette is
loaded when the WebUI opens and cannot be changed from within the UI.

### Configure OpenRouter

A regular server seeds a disabled `openrouter` entry automatically, so you can
set a credential and enable it in System, then restart. To configure it
yourself instead, add an entry of kind `openrouter` to the managed TOML or to
an explicit configuration file using the OpenRouter block in
[the example](docs/aodev.example.toml).
Set `OPENROUTER_API_KEY` in the aodev process environment and reference its name
with `api_key_env`. You can also set `api_key` in TOML or stage it with
`PATCH /v1/system/config`. A direct key takes precedence and is masked in
configuration reads and logs. Restart the server to apply managed changes.

Use an exact OpenRouter model ID as `model` for CLI chat, or choose one from
the backend catalog when configuring an agent. The catalog works without a
default model. With a default set, `uv run aodev backends check openrouter`
checks the key and model without generating a response. Agents with tools need
a model with a tool-capable endpoint. [OpenRouter tool calling](https://openrouter.ai/docs/guides/features/tool-calling.md)

### Backend default versus catalog model

A backend's `model` is its default model. Catalog backends (Ollama, Reflection, OpenRouter)
support model discovery without a default: `uv run aodev backends check <id>` verifies the
configured default and reports `ok: false` with guidance when no default is set. That result is
not a provider failure — the catalog can still be read and an agent or standalone turn can select
a catalog model explicitly.

For a standalone `aodev run` or `aodev chat` turn without an effective model, generation fails
with `model_required` before contacting the provider. The error names the configuration option
that can satisfy it:

- Ollama, Reflection or OpenRouter: set `model` in that backend's configuration, or select a
  catalog model for the agent.
- llama.cpp: set `model_path` to a GGUF file or `model` to a Hugging Face model ID.

Apple Foundation Models and stub use their own platform or built-in model and never require a
configured `model`.

## Prepare a change for review

Review the patch with `git status`, `git diff` and `git diff --check`. Run
`just web-install` if you need to check the WebUI on a fresh clone. Choose
the checks that match the files you changed:

- Python: `just py-test`, then `just py-lint`.
- HTTP API: `just api-lint`, then `just conformance-py`.
- WebUI: `just web-test`, `just web-lint`, then `just web-build`.
- Rust: `just rs-test`, then `just rs-lint`.

Stage the intended files with `git add`, review them with `git diff --cached`,
and create the commit with `git commit`.
