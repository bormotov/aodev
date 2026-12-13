# Design

## Context

The API `getInfo.version` is the contract version (`1.0.0`); the Python server package and WebUI release versions are independently declared in their package metadata (currently both `1.4.0`). `getInfo` currently has no field for the server package release. `System.tsx` already displays the UI version, build time and commit, but Vite defines the latter two only from `BUILD_TIME` and `COMMIT` environment variables. The `aodev-devtools up` launcher is the local entry point used by `just up`.

## Goals / Non-Goals

**Goals:**
- Keep API contract version and UI release version distinct in the System snapshot.
- Report and display the server implementation release independently of the API contract version.
- Provide useful source revision metadata in local `just up` builds and expose the UI release version from the product mark.

**Non-Goals:**
- Change the API contract version or add a separate server package version endpoint.
- Add a release/versioning workflow or change version numbers.

## Decisions

- Retain `getInfo.version` as the API version and relabel it in the UI; keep the existing UI package version as the UI version. This avoids conflating independent release tracks.
- Add optional `server_version` to the `Info` response schema. The Python MVP fills it from the installed `aodev-server` distribution version; another implementation reports its own release when known. The field stays optional so existing and future implementations without a discoverable package version remain conformant and clients can tolerate omission.
- Set build metadata in the local launcher environment before starting the WebUI. Derive the commit from the repository when available and use the launch/build time when `BUILD_TIME` is not explicitly supplied. Preserve explicit `COMMIT` and `BUILD_TIME` overrides for reproducible or packaged builds. If Git metadata is absent, leave commit unavailable instead of inventing a revision.
- Put the UI release version in the product mark's native title hint, sourced from the same build constant used by the System snapshot.

## Risks / Trade-offs

- [Local launch occurs outside a Git checkout] → Commit remains explicitly unavailable; build time remains available from the launch environment.
- [Explicit build metadata is stale] → Existing environment overrides remain authoritative for callers that intentionally provide them.

## Migration Plan

The `getInfo` schema change is additive and optional, so no coordinated API version bump is needed. Update the Python response, generated WebUI types, labels/header and local launcher, then verify the System page shows API, server and UI versions alongside available build metadata.
