# Tasks

## 1. Contract and conformance

- [x] 1.1 Document `invalid_host` in the contract and regenerate affected types; verify `just api-lint` and generation checks.
- [x] 1.2 Add black-box routing-error checks without credentials and verify the conformance suite against both unauthenticated and token-configured deployments.

## 2. Server and CLI

- [x] 2.1 Reconcile settings, token file creation and middleware with environment precedence, secure permissions, atomic rotation and live invalidation; test persistence, rotation, failures and 401 behavior.
- [x] 2.2 Enforce loopback-only `--no-auth`, conformance defaults and Host validation with configured allowlist; test loopback, non-loopback, IPv6 and invalid hosts.
- [x] 2.3 Route generic 404/405 before auth and negotiate safe HTML or problem JSON; test Accept priorities, CSP, Allow, public errors and protected resource paths.
- [x] 2.4 Add token commands and startup login URL with `--open`; test config/database selection, environment-token rotation refusal, URL construction and browser invocation.
- [x] 2.5 Update server configuration and authentication documentation and verify examples and Python server tests and lint.

## 3. Launcher

- [x] 3.1 Implement deterministic UI input hashing, successful-build stamp and conditional frozen dependency installation; test unchanged and changed inputs and `--rebuild`.
- [x] 3.2 Implement `up` and `dev` process supervision, readiness, proxy configuration, option forwarding and browser opening; test fake children, timeout, busy ports, crash, SIGINT and SIGTERM cleanup.
- [ ] 3.3 Add `just up` and `just dev` and document prerequisites and options; verify both commands and devtools tests and lint on supported environments.
  - Partially complete: commands, documentation and macOS checks are done; Linux checks remain pending. See [verification.md](verification.md).

## 4. Web UI

- [x] 4.1 Consume and remove token fragments before hash routing, persist credentials and auto-connect using a protected probe; test precedence, reload, 401, sign-out and unreachable retry.
- [x] 4.2 Add app-route and missing-session views with appropriate navigation and signed-out behavior; test each state without weakening CSP or safe rendering.
- [x] 4.3 Update quick start and AGENTS.md for login and commands; run web tests, lint, build and generated-type checks.

## 5. Integration

- [x] 5.1 Exercise login URL, reload, wrong token, sign-out and both not-found paths in browser end-to-end tests.
- [x] 5.2 Run Python lint/tests, API lint, WebUI checks and conformance in both authentication modes; record results and any environment limitations.
