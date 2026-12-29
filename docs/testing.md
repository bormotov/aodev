# Development commands and testing

Run from the repository root. Use `just --list` to check available recipes.

## Setup and checks

```sh
just sync          # uv sync and documentation build
just sync-apple-fm # uv sync --all-packages --extra apple-fm (Apple Foundation Models SDK)
just up            # build and serve the UI and API
just dev           # run the API and Vite development server
just api-lint      # validate the contract and generated system description
uv run --package aodev-devtools aodev-devtools api gen-system-info  # regenerate the installed description
just docs-memory   # compile the built-in documentation memory artifact
just docs-memory-check  # fail when the generated documentation artifact is stale
just py-build      # compile documentation, then uv build
just py-test       # uv run pytest
just py-test-integration  # uv run pytest -m integration
just py-lint       # uv run ruff check . && uv run ruff format --check .
just rs-test       # cargo test --workspace
just rs-lint       # cargo fmt --all --check && cargo clippy --workspace --all-targets -- -D warnings
```

## Ideas scenario conformance

The optional Ideas HTTP suite skips unless the server advertises both
`project-board-runs` and `scenario-runs-ideas`. Run it against a disposable configured server with
an active workspace and a deterministic, tool-free agent backend. The suite creates its own
project, board, card, agent and run, then removes them. The launch request keeps the card brief as
the initial message and supplies its roster and proposal limit separately:

```json
{
  "launch_id": "ideas-launch-1",
  "task_type": "ideas",
  "agent_participants": [
    {"agent_id": "agent-a", "display_name": "First"},
    {"agent_id": "agent-b", "display_name": "Second"}
  ],
  "max_proposals": 3
}
```

Use the same base URL and token setup as the Configured Projects fixture, then run
`uv run --package aodev-conformance pytest api/conformance/tests/test_scenario_runs.py`.
Implementations without the capability skip the suite and continue to support the original four
card types and launch payloads.

`api/conformance/fixtures/scenario-results.json` contains a scored result and a degraded result
with an unscored option. Both are checked against `project_board_result`. Read the collection at
`GET /v1/workspaces/{workspace_id}/projects/{project_id}/board/results`; attach a listed ID to a
later run with `input_result_id`. The attachment is independent of source session availability.
An unknown, incomplete, inaccessible or foreign result must return
`project_board_result_not_found` without creating a run.

## Review scenario conformance

Use a disposable server with a bearer token, an active workspace and
`scenario-runs-review`, `scenario-runs-ideas` and `project-board-runs`.
Run `uv run --package aodev-conformance pytest api/conformance/tests/test_review_scenario.py -rs`
with the same base URL and token as the configured project profile. Launch
validation exercises any available backend. Set `CONFORMANCE_REVIEW_BACKEND_ID`
to the ID of a configured deterministic backend to enable the scripted cases.
Both memberships use that backend and have distinct display names.

Configure the backend to return the following responses by draft and phase.

| Initial description | Script |
|---|---|
| `Conformance Ideas reference.` | Return valid Ideas proposals, grouping and scores so a reference is published. |
| `Conformance Review with Ideas reference.` | Require the Ideas result as a separate attachment and submit an empty review. |
| `Conformance Review publication.` | Submit two blocking comments. Hold the revision response long enough for the test client to poll and close the first blocker. Return `Conformance Review revised.` with an answer to both comments. Keep the remaining blocker open during the author check. |
| `Conformance Review stopped.` | Submit two blockers and hold the revision response for the Stop request. Return the revision if the backend receives no cancellation. |
| `Conformance Review with published reference.` | Require the published Review result as a separate attachment and submit an empty review. |

A 10-second delay during scripted revision leaves time for the HTTP closure
and cancellation assertions. Keep other phases immediate so polls complete
within 30 seconds. Use a valid ordinary reply for the follow-up after Stop.
The fixture creates and cleans up its own project, sessions and agent.

## Debate scenario conformance

Use a disposable server advertising `scenario-runs-debate`,
`scenario-runs-ideas` and `project-board-runs`. Run
`uv run --package aodev-conformance pytest api/conformance/tests/test_debate_scenario.py -rs`
with the test server's base URL and bearer token. The launch validation runs
with any backend. Set `CONFORMANCE_DEBATE_BACKEND_ID` to a deterministic
backend for the scripted cases. If the deployment can authenticate agents
over HTTP, set `CONFORMANCE_DEBATE_AGENT_TOKEN` to a project-accessible agent
credential for the human-only continuation check. Both memberships share one
agent with distinct display names, One and Two.

| Initial description | Deterministic behavior |
|---|---|
| `Conformance Debate intervention.` | Independently seed identical text from each member. In round one, Two critiques One's idea, One replies, and Two leaves the objection disputed. Return no new ideas. Keep each model phase visible for at least one second. In round two, honor the closure and constraint in the committed inputs, and have each member answer the assigned cost question. |
| `Conformance Debate empty.` | Seed one idea from each member. Return valid empty critique and new-idea lists. |
| `Conformance Debate repeated.` | Seed two ideas. Two objects to One's idea and receives a reply. Two leaves it disputed. In round two, One replies to the carried objection with the same argument surrounded by whitespace and Two repeats the disputed verdict and argument. Add no new ideas. |
| `Conformance Debate publication.` | In round one, One and Two each seed one idea and critique the other's. Three seeds nothing and also critiques Two's idea. One withdraws with a reason. Two replies to One and Three. One's verdict fails and Three resolves their own objection. In round two, leave the outstanding objection unresolved and submit one distinct new idea from Two. All other new-idea lists are empty. |
| `Conformance Debate failure.` | Seed from both members, then fail every scheduled critique. |
| `Conformance Debate reference.` | Require the completed Debate document as a separate reference and return valid seeds followed by empty round submissions. |

Select scripts by the exact initial description, phase, round and membership.
Each response must use the run-local IDs from the request. An empty response
is a valid list in optional phases. Keep responses within the 30-second poll
window and return a valid ordinary response after Stop. The fixture owns its
project, agent and sessions.

`just up` and `just dev` accept `--no-open`, `--port`, repeatable `--config`, `--db` and server arguments after `--`; `up` also accepts `--rebuild`. Set `AODEV_VITE_PORT` to change the Vite port.

## Conformance profiles

Run `just conformance-py` for an isolated authenticated server with OpenSpec fixtures.
For an existing test server use `CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 just conformance`.

The default authenticated Python profile exercises board edit reviews, including
ordinary approvals, group participants, competing writers, cancellation and
historic launch inputs. The server needs authentication, project support and a
session store that handles both board edits and turn admission. For a targeted
run, use `uv run --package aodev-conformance pytest api/conformance/tests/test_board_edit_approvals.py -rs`
against that fixture. Tests use the `conformance` backend and skip when
`project-board-edit-approval` is absent.
The following examples start their own local fixtures. Use disposable test credentials.

```sh
CONFORMANCE_TOKEN=test-token AODEV_CONFORMANCE_MEMORY=1 uv run python scripts/conformance_py.py  # authenticated isolated Memory conformance
CONFORMANCE_TOKEN=test-token AODEV_CONFORMANCE_RESTART_CHECK=1 uv run python scripts/conformance_py.py  # Memory conformance plus HTTP persistence check across restart
AODEV_CONFORMANCE_REFLECTION=1 uv run python scripts/conformance_py.py  # authenticated conformance with a deterministic Reflection fixture
AODEV_CONFORMANCE_OPENROUTER=1 uv run python scripts/conformance_py.py  # OpenRouter conformance across a restart with a local fixture
AODEV_CONFORMANCE_CONFIG_SEED=1 uv run python scripts/conformance_py.py  # tolerate-and-seed conformance on a disposable regular server with a missing kind and opaque entries
```

For change plans, start the fixture in one terminal and run the HTTP tests in another.
Stop the fixture after the tests.

```sh
AODEV_E2E_CHANGE_PLANS=1 CONFORMANCE_TOKEN=test-token uv run python scripts/conformance_py.py --serve-authenticated 8000  # authenticated server with the authorized deterministic plan proposer used by the WebUI end-to-end suite
CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 CONFORMANCE_TOKEN=test-token CONFORMANCE_CHANGE_PLAN_AGENT_ID=plan-proposer uv run --package aodev-conformance pytest api/conformance/tests/test_change_plans.py  # change-plan conformance against that server
```

## CLI examples

```sh
uv run aodev run "hello"           # one turn against the default stub backend
uv run aodev chat                  # one turn per stdin line
uv run aodev backends list         # list configured backends (id<TAB>kind) to stderr
uv run aodev backends check stub   # check a backend's readiness
uv run aodev backends check llamacpp --load  # load model and report GPU offload
uv run aodev run "hello" --backend stub --config ./aodev.toml  # explicit backend and config
```

## Local model integration tests

Live llama.cpp tests use a 16384-token context by default. Set
`AODEV_TEST_LLAMACPP_N_CTX` to a positive integer to override it, or to
`0` to use the model metadata context. Negative and malformed values are rejected.

```sh
AODEV_TEST_LLAMACPP_N_CTX=8192 uv run pytest py/packages/inference/tests/integration/test_llamacpp_live.py
```

`just py-test` can include live tests. For a run without integration tests use
`uv run pytest -m 'not integration'`. Select individual live tests by path because
the streaming tests use only the general integration marker.

```sh
# llama.cpp defaults to HF model google/gemma-4-12B-it-qat-q4_0-gguf. Override with AODEV_LLAMACPP_MODEL.
uv run pytest -m integration py/packages/inference/tests/integration/test_llamacpp_live.py
# Gemma 4 workspace tool round trip through the server composition.
uv run pytest -m 'integration and llamacpp' py/packages/server/tests/integration/test_llamacpp_workspace_smoke.py
# Ollama defaults to http://localhost:11434 and model gemma4:12b. Override with AODEV_OLLAMA_URL / AODEV_OLLAMA_MODEL.
uv run pytest -m integration py/packages/inference/tests/integration/test_ollama_live.py
```

### MCP conformance profile

Use a disposable authenticated MCP-enabled server with a deterministic backend
and operator-provisioned connections. No desktop applications or live account
credentials are required. Provision a local stdio or explicitly trusted HTTP
fixture that publishes two pages. The first contains `counter`. The second
contains `fail` and `execute_blender_code`. Each accepts an object with a string `raw`. Counter returns the
incremented per-client counter as plain text, starting at 1. Fail returns a
tool error. Provision a second connection whose discovery fails, and an OAuth
HTTP fixture with a disposable authorization server that automatically consents,
supports PKCE and dynamic registration, and rejects requests without a valid
grant. Use the corresponding stable tool aliases supplied by the implementation.
The implementation derives aliases as `mcp_<connection-digest>_<tool-name>` from
the connection ID and original remote tool name; incompatible or overlong names
are sanitized with a fallback digest. A fixture publishing `counter` and `fail`
therefore uses values of the form `mcp_<digest>_counter` and `mcp_<digest>_fail`
with the same `<digest>` for that connection.

Run the HTTP suite with the operator's test token and fixture IDs:

```sh
CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 \
CONFORMANCE_TOKEN=test-token \
CONFORMANCE_MCP_CONNECTION_ID=counter-connection \
CONFORMANCE_MCP_BROKEN_ID=broken-connection \
CONFORMANCE_MCP_COUNTER_ALIAS=fixture_counter \
CONFORMANCE_MCP_FAIL_ALIAS=fixture_fail \
CONFORMANCE_MCP_OAUTH_ID=oauth-connection \
uv run --package aodev-conformance pytest api/conformance/tests/test_mcp_integrations.py -rs
```

The IDs and aliases in this example are placeholders to replace with the
provisioned fixture's identifiers and the implementation-supplied aliases.
Set `CONFORMANCE_NONOPERATOR_TOKEN` on
deployments that support nonoperator identities. For restart persistence, run
the same suite with `CONFORMANCE_MCP_PHASE=started` and a unique
`CONFORMANCE_MCP_RESTART_MARKER`, restart against the same disposable data
directory, then rerun with phase `restarted` and the same marker.

Without fixture variables the specialized checks skip. A native-only server
skips all MCP tests based on `GET /info`. Collection itself needs no server.

```sh
uv run --package aodev-conformance pytest --collect-only api/conformance/tests/test_mcp_integrations.py
```

The repository provides `scripts/mcp_conformance_fixture.py` for the
paginated stdio catalog and the automatically consenting OAuth fixture.
Create a disposable TLS certificate, then start the OAuth fixture in its own
terminal.

```sh
mkdir -p /tmp/aodev-mcp-conformance
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost \
  -keyout /tmp/aodev-mcp-conformance/key.pem \
  -out /tmp/aodev-mcp-conformance/cert.pem
uv run python scripts/mcp_conformance_fixture.py --oauth \
  --cert /tmp/aodev-mcp-conformance/cert.pem \
  --key /tmp/aodev-mcp-conformance/key.pem
```

The MCP `fail` tool supports deterministic cases through its `raw` argument:
`safe-diagnostic` returns the safe Blender-style cause
`ModuleNotFoundError: No module named 'encodings'` after warning noise;
`unsafe-diagnostic` returns only prose and a path; and `secret-diagnostic`
includes `AODEV_CONFORMANCE_MCP_SECRET` alongside that cause. The HTTP agent-turn check verifies safe excerpts in returned events
and persisted history, generic fallback for unsafe content, a following counter
call, and reuse of the same connection. Keep fixture secrets disposable.

The same fixture accepts `bridge-refused`, `bridge-timeout` and `cli-timeout`
to exercise the three sanitized Blender causes. Its `slow` case waits two
seconds. The suite sets a one-second execution timeout for that call and
restores the original setting afterward. A turn with the advertised
`execute_blender_code` tool loads the packaged `using-blender` Skill by name
without a saved attachment. Keep the packaged Skill root enabled for this check.

Start the Python operator fixture in a second terminal with the same test
certificate and explicitly trusted hostname.

```sh
AODEV_CONFORMANCE_MCP=1 AODEV_CONFORMANCE_BUILT_IN_SKILLS=1 CONFORMANCE_TOKEN=test-token \
AODEV_CONFORMANCE_DATA_DIR=/tmp/aodev-mcp-conformance/data \
AODEV_MCP_TRUSTED_HOSTS=localhost \
SSL_CERT_FILE=/tmp/aodev-mcp-conformance/cert.pem \
uv run python scripts/conformance_py.py --serve-authenticated 8000
```

Register a stdio connection through POST /v1/mcp-integrations using the
workspace's absolute `.venv/bin/python` as its command and the absolute
`scripts/mcp_conformance_fixture.py` path as the sole argument. Register the
OAuth connection with URL `https://localhost:18443/mcp` and auth mode
`oauth`. Use the returned IDs for the two fixture variables and set
`SSL_CERT_FILE` to the disposable certificate when running the suite. For the
broken fixture use a stdio command pointing to a nonexistent executable.

The management profile exercises configuration, authorization and discovery.
The agent-turn scenario runs through the session connection runtime: it
verifies that the failing connection is isolated, that the counter connection
is reused across turns within each session and isolated between sessions, and
that a tool failure becomes a sanitized `[tool error]` result. Provide the
counter, broken and OAuth connection IDs plus both implementation-supplied
aliases as described above; checks without their fixture variables skip.

To exercise the packaged Skill catalog and attachment API against the same
fixture, set `CONFORMANCE_BUILT_IN_SKILL_NAME=using-blender` and include
`api/conformance/tests/test_built_in_skills.py` in the pytest invocation.

### MCP execution deadline integration checks

Run the real SDK clients against disposable stdio and Streamable HTTP servers
from the repository root. The HTTP fixture binds loopback and uses a
disposable TLS certificate generated by `openssl`. No Blender process is needed.

```sh
AODEV_TEST_MCP_DEADLINES=1 uv run pytest -m integration py/packages/server/tests/test_mcp_deadlines_integration.py
```

Each transport waits 45 seconds for a tool that emits no progress under the
330-second default, with the idle interval set to one second. Each then
checks a one-second tool deadline, reconnects and reads the fixture's
submission log to verify that the expired operation was submitted once.
Allow about two minutes for the two checks.

## Task result history conformance

`api/conformance/tests/test_task_result_history.py` requires a server that
advertises `task-result-history`. Existing board, session panel, task link,
approval and scenario cases discover the capability before choosing the
workflow write version. Keep running the legacy profile to check v1.

The deterministic backend uses `/fail` for terminal ordinary execution,
`/slow` as the Ideas brief for a run that can be stopped while active, and
`/task-history-context` to echo the admitted project data delivered to the
model. The snapshot case verifies the literal input in the transcript and
uses `/board-inspect` to page the original history after a later result commits.
The fixture drives explicit agent completion with `/board-finish` and gives
manual finishes with `board-history-tie-` request IDs identical timestamps to
verify pagination by commit order.
The default authenticated profile runs these cases alongside group chat,
task links, board approvals, Ideas, Review and Debate. It exercises scenario
Stop over HTTP. Interrupted-run recovery after a server restart is covered
by the SQLite migration and recovery tests.
The default profile uses the local human identity. The Debate check for a
separate agent credential requires `CONFORMANCE_DEBATE_AGENT_TOKEN` in a
fixture that supports that identity.
