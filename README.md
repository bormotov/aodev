# aodev

Agent platform exposed as an HTTP API.

For local use, install `uv`, `just`, the Node version in `web/.node-version`, and
the pnpm version in `web/package.json`. From the repository root:

```sh
uv sync
just up
```

The launcher builds the UI, starts the API and opens a login link. Use
`just up --no-open` to open the printed link yourself, or `just dev` to run
the API with Vite. Run `uv run aodev token --url` to print a login link again;
see [the WebUI guide](web/README.md) for options, sign-out and token rotation.
See [AGENTS.md](AGENTS.md) for layout, rules and commands.
