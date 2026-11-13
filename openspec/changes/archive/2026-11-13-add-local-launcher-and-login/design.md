# Design

## Context

The server settings already contain a local-token concept, while authentication middleware reads the environment directly. The UI currently uses hash routes and offers session storage by default; Vite has a fixed API proxy. The existing server spec promises problem JSON for all errors and the UI spec promises session storage, both revised by these deltas.

## Goals / Non-Goals

**Goals:** Preserve the contract's public operations and strict UI CSP while providing a usable, protected single-origin default and a supervised development workflow.

**Non-Goals:** Identity providers, accounts, TLS termination, distribution directories, Windows and automatic process restart.

## Decisions

- Resolve a single effective credential from the configured environment first, otherwise a securely created file adjacent to the selected database. Local credentials must be read on requests (or equivalent cross-process invalidation) so atomic rotation takes effect in a running server. Environment credentials cannot be rotated by the CLI. Fail closed on unreadable or insecure token files; do not log the token except the explicitly requested login URL. This avoids a stale in-memory credential and avoids pretending a CLI can mutate its parent environment.
- Reject `--no-auth` on non-loopback before binding; conformance stays loopback and unauthenticated. Host validation occurs before routing and authentication, normalizes host/port and IPv6 safely, and uses explicit loopback names plus allowlisted hosts. Avoid wildcard trust and forwarded Host headers. An environment token remains available for authenticated conformance runs using a separately configured deterministic backend deployment.
- Resolve routes and allowed methods before bearer checks, but retain authentication on matched protected operations including unknown resource IDs. Negotiate only routing-level 404/405 using Accept quality values; preserve problem JSON as the default, 405 Allow headers and domain errors. Static assets retain their existing CSP; error HTML has its own restrictive CSP.
- Use fragment credentials and remove them before the existing hash router initializes. Persist the selected origin and token locally; sign-out clears credentials and protected calls, including streams, return to sign-in on 401. Public `getInfo` alone is insufficient to verify authentication, so probe a protected operation. A login fragment takes precedence over stale saved credentials. Retain hash session links and avoid treating arbitrary unknown static paths as SPA routes.
- Devtools owns process groups, bounded readiness checks and shutdown escalation. `up` hashes relative names and contents of source, package metadata, lockfile and contract, plus build configuration and generation inputs that affect output; stamp only after successful generation/build. Install only for missing dependencies or a changed lockfile. `dev` configures Vite's proxy from the selected API address and opens the Vite origin with the same token fragment. `--port` selects the API port; document Vite's configurable port and report collisions. `uv sync` is a prerequisite, not a launcher side effect. Browser opening occurs once, after all readiness checks; the standalone server's `--open` uses its own readiness lifecycle.
- Keep login URL output explicit on startup as requested; do not put it in log records or child output prefixes that accidentally duplicate secrets. URL construction maps wildcard binds to a reachable loopback URL and brackets IPv6 correctly.

## Risks / Trade-offs

- [Token in terminal scrollback and browser history] → Fragment is not sent in HTTP requests; immediately remove it and document rotation.
- [Persistent localStorage is script-readable] → Preserve restrictive CSP and safe Markdown; avoid remote images and injected HTML.
- [Routing precedence could expose protected data] → Return only generic route/method errors before authentication and test matched resource paths without credentials.
- [Supervisor races or descendant processes] → Test signals, timeouts, process groups and crashing children on supported platforms.
- [Build stamp misses an input] → Include build configuration and generation inputs; expose `--rebuild` and test invalidation.

## Migration Plan

Update the contract and conformance first, then server and CLI, launcher and UI. Document that existing scripts need a bearer token or explicit loopback `--no-auth`. Roll back by stopping the server and restoring the previous code; the private token file can be retained securely or removed by the operator. No database migration is required.
