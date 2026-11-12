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
