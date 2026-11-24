# HTTP conformance

The tests use `CONFORMANCE_BASE_URL` with the `/v1` suffix and send
`CONFORMANCE_TOKEN` as a bearer token when supplied.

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

The default `just conformance-py` profile is disk-free. It skips the Projects
lifecycle checks because it has no active workspace.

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
