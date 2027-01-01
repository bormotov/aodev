# HTTP conformance

Implementations advertising `tool-approvals` must pass
`tests/test_tool_approvals.py`. Its deterministic `/approval <case>` fixture
supports `echo-a`, `echo-b`, `command` and `forbidden` as described in the
conformance backend profile. The suite verifies one-off and reusable decisions,
canonical identity separation, policy precedence, active listing and revocation,
call attribution, and that structured informational answers issue no approval.

The tests use `CONFORMANCE_BASE_URL` with the `/v1` suffix and send
`CONFORMANCE_TOKEN` as a bearer token when supplied. Set
`CONFORMANCE_REQUIRE_MEMORY_PERMISSIONS_V2=1` when the implementation under
test is expected to advertise the Agent and Role write cutover. The local
Python conformance launcher requires this capability in its default suite.
The Memory profile creates its own workspace so scoped session writes exercise
creation provenance.

## Session branching fixture

Run the branching checks against a durable deployment advertising
`session-branching`. The deterministic backend accepts `/ask-user-batch`,
which calls `echo`, pauses on a two-question `ask_user` form, and has a
second `echo` call queued for after the answer. Both sessions must inherit
the first result and execute their own remaining call.

## Configured Projects fixture

Run the Projects tests against a regular server with an active workspace and an
isolated test data directory. The tests discover the workspace ID through
`GET /v1/info` and create and delete their own project records via HTTP. Set
`CONFORMANCE_PROJECT_DIRECTORY` to the canonical workspace-relative path of an
existing readable directory to include positive directory checks. To also test
access denial, set `CONFORMANCE_PROJECT_INACCESSIBLE_DIRECTORY` to an existing
workspace-relative directory that the server account cannot access.

For example, prepare a Python server fixture from the repository root:

```sh
fixture_dir=$(mktemp -d)
mkdir -p "$fixture_dir/workspace/repo"
printf '[workspace]\nroot = "%s/workspace"\n' "$fixture_dir" > "$fixture_dir/config.toml"
uv run aodev serve --config "$fixture_dir/config.toml" --config-no-save \
  --data-dir "$fixture_dir/data" --host 127.0.0.1 --port 18328
```

With the server running, use its token and run the Projects checks:

```sh
CONFORMANCE_BASE_URL=http://127.0.0.1:18328/v1 \
CONFORMANCE_TOKEN="$(uv run aodev token --data-dir "$fixture_dir/data")" \
CONFORMANCE_PROJECT_DIRECTORY=repo \
  uv run --package aodev-conformance pytest api/conformance/tests/test_projects.py
```

`tests/test_projects.py` branches on `session-project-move`. A server
advertising only `projects` still runs the project lifecycle checks and verifies
that `updateSession` rejects both a valid `project_id` and explicit `null`. A
server advertising `session-project-move` also runs assignment, switching,
repeat, omission, detach, filtered listing, deletion eligibility, malformed and
missing destinations, unknown fields, mixed patch rollback, and busy-session
checks. Run `just conformance-py` for the local Python fixture; inspect the
pytest summary and confirm the membership test did not skip. For another
implementation, use the configured server above and check `GET /v1/info` for
`session-project-move` before expecting the move cases to execute.

## Contextual Skill catalog fixture

Before starting the configured server, add a Skill named `Catalog fixture` to
the workspace and both project directories. The suite uses these descriptions
to distinguish definitions that share the same name.

| Root | Skill description |
| --- | --- |
| Workspace root | `Workspace fixture` |
| `CONFORMANCE_PROJECT_DIRECTORY` | `Project fixture` |
| `CONFORMANCE_CATALOG_ALTERNATE_DIRECTORY` | `Alternate project fixture` |

For the Python fixture above, prepare these files before launching the server.

```sh
write_catalog_skill() {
  mkdir -p "$1/.agents/skills"
  printf '%s\n' '---' 'name: Catalog fixture' "description: $2" '---' \
    'Fixture instructions.' > "$1/.agents/skills/catalog-fixture.md"
}
write_catalog_skill "$fixture_dir/workspace" 'Workspace fixture'
write_catalog_skill "$fixture_dir/workspace/repo" 'Project fixture'
write_catalog_skill "$fixture_dir/workspace/alternate" 'Alternate project fixture'
```

Use the same `CONFORMANCE_BASE_URL` and `CONFORMANCE_TOKEN` as above.

```sh
CONFORMANCE_PROJECT_DIRECTORY=repo CONFORMANCE_CATALOG_ALTERNATE_DIRECTORY=alternate \
  uv run --package aodev-conformance pytest api/conformance/tests/test_skill_catalog.py
```

The tests create and edit project records through HTTP and use the resulting
qualified Skill references to update an agent.

## Change plan fixture

Use a disposable regular test server that advertises `change-plans` and
supports Agents, managed Skills, sessions and turn events. Provision a
dedicated active global agent with plan submission enabled, explicit
host-managed global creation authority, and no Skill attachments. Give the
agent a deterministic tool-capable backend. The suite attaches and detaches
a temporary Skill to test an existing reference that becomes unavailable
between submission and apply.

For a Python test deployment, seed the agent with the host-side store before
starting the server. The pattern from
`py/packages/server/tests/test_change_plan_integration.py` is
`await store.create_agent(Agent("plan-proposer", "Plan proposer",
backend_id="plan-fixture", change_plans_enabled=True))` on a
`SqliteSessionStore` in the fixture data directory. Add `plan-proposer` to
`change_plans.global_proposer_ids` in the regular configuration or the
equivalent `ChangePlanSettings` when composing the test app. Expose the backend
as `plan-fixture` and serve on loopback with a test bearer token. Use regular
turn handling so the session binds submissions to the authenticated viewer.

Adapt the scripted backend from that integration test to read each new turn's
user message. When the message starts with `/change-plan-fixture `, parse the
suffix as the complete plan JSON object and call `submit_change_plan` once
with that object as its arguments. On the next completion with the tool result,
finish the turn with a short text reply. Send invalid fixture payloads to the
tool too, so the real submission validator handles them. The prefix is a
test backend convention. The suite sends ordinary HTTP turn requests.

With the fixture running, use its URL, token, and proposer ID.

```sh
CONFORMANCE_BASE_URL=http://127.0.0.1:18328/v1 \
CONFORMANCE_TOKEN="$fixture_token" \
CONFORMANCE_CHANGE_PLAN_AGENT_ID=plan-proposer \
  uv run --package aodev-conformance pytest api/conformance/tests/test_change_plans.py
```

The request and bearer checks can run on a supporting deployment without a
scripted proposer. The bearer check needs `CONFORMANCE_TOKEN`. The
plan lifecycle and event checks need `CONFORMANCE_CHANGE_PLAN_AGENT_ID`.
The default disk-free `just conformance-py` profile omits `change-plans`,
so pytest skips the optional suite at capability discovery.

## Board session summaries

Run `just conformance-py` with the authenticated SQLite fixture. It enables
projects and supplies the deterministic `conformance` backend for active and
waiting turns. The launcher also enables the equal launch timestamp assertion
through `CONFORMANCE_BOARD_SUMMARY_TIES=1`. The same suite covers session moves
and deletion. The summary cases skip on servers without
`project-board-session-summaries`, while the existing board and history cases
continue to run under their own capabilities.

### Task-session links

The authenticated `just conformance-py` fixture runs
`tests/test_task_session_links.py`. The tests discover the active workspace and
gate capable cases on `task-session-links`. The legacy HTTP fixture advertises
projects and boards and verifies gating before the first link request.

The scripted `conformance` backend supports JSON arguments for `/board-add`,
`/board-take` and `/board-inspect` in ordinary turns. Link cases use both commands, the Run endpoint
and Take into chat. The group case uses `/slow` to keep one answer active while
checking admission rejection. All tests use disposable boards and conversations
and observe them through HTTP.

### Task artifact references

The task artifact suite requires `task-artifact-references` and the
deterministic `conformance` backend. It submits normal agent turns with JSON
arguments to `/board-add`, `/board-attach`, `/board-inspect`, `/board-take`,
`/board-finish` and `/board-detach`. It reads the board, result history and
reverse OpenSpec links, and answers input removal through the approval API.

The archive case uses the disposable `task-artifact-archive-fixture` directory.
It contains a current `archive-sample` with Tasks section `2` and an older
unlinked archive of the same name. In this profile,
`/tool conformance_archive_task_artifact move` moves that seeded change into
the dated archive and creates a new current change of the same name.
