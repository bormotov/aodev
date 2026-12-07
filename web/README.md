# WebUI

The browser client depends only on the HTTP contract in `../api/openapi.yaml`.
Use the Node version in `.node-version` and the pnpm version in `package.json`.
From the repository root, `just web-install` installs the locked dependencies;
`just web-dev` starts Vite with `/v1` proxied to `127.0.0.1:8000`.

`just web-gen` regenerates API types and `just web-gen-check` checks for drift.
Use `just web-build`, `just web-test`, `just web-lint`, and `just web-e2e` for
the build and checks. The build in `web/dist` can be served from a static host;
the Python server's optional `--web-dir web/dist` enables same-origin serving.
Cross-origin API use requires the server to permit the UI origin through CORS.

Assistant reasoning is collapsed by default; available backend, model and token usage are shown
with the response. Unknown future content parts are ignored by the renderer.

## Project boards

On a server with project board support, open **Projects**, edit a project,
select **Enable Kanban board** and save. **Open board** shows Backlog,
In progress and Done. Use **New card** to add work, **Take** to move it into
progress and **Finish** to mark it done. The original taker stays visible.
Use **Rename** in a column to change its label.

Select a card title to open it directly, or use **Copy link** to share its
address with someone who can access the project. To pause access, clear
**Enable Kanban board** in project settings and save. Re-enabling restores
the same columns, cards and links.

# Local launcher

Install the pinned Node version and pnpm, then run `uv sync` from the repository root.
`just up` builds the UI when needed and serves it with the API. `just dev` starts
the API and Vite with a proxy. Both print a login URL and open it in a browser;
pass `--no-open` to suppress opening. Both accept `--port`, `--config` and `--db`;
pass additional `aodev serve` arguments after `--`. `just up --rebuild` forces a
UI rebuild. Set `AODEV_VITE_PORT` to change the development UI port (default 5173).
Linux and macOS are supported. Run `just web-install` before `just dev` if the
web dependencies have not been installed.

The login link contains a token in its URL fragment. The UI removes the fragment
before routing, saves the token and server URL in browser local storage, and
checks a protected operation when connecting. A reload reconnects automatically.
Use **Sign out** to clear saved credentials. If the server cannot be reached,
start it and retry; if authentication fails, obtain the token with
`uv run aodev token` and enter it on the connection screen. `uv run aodev token
--rotate` replaces a file-based token; use the new login link afterward. Tokens
provided through the environment must be changed in that environment instead.
