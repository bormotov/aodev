# Design

## Context

The Python runtime is split across four members of a virtual uv workspace. The current Python build compiles the documentation corpus before invoking `uv build`. The dev launcher builds the WebUI with pnpm and hands the resulting `web/dist` to the server as an explicit `--web-dir`. The root `VERSION` already governs the product version.

## Goals / Non-Goals

- Make the local release build and the GitHub Actions build use the same entry point.
- Keep the wheel portable across the supported Linux and macOS release targets. Builds and inference checks for the Rust server, standalone executables, offline installation bundles and registry publication are outside this change.

## Decisions

### Compose the release in an isolated build directory

Add a release command to the existing developer tooling and expose it through `just release-wheel`. Run the existing version consistency check, generate the built-in documentation, and build production web assets from the frozen pnpm lockfile and current API contract. Stage the four existing module trees and a release-only manifest in a temporary directory. Build a single `aodev` wheel from that directory with `uv build --wheel`. The staging layout avoids changes to the workspace import structure or editable package builds.

Populate the release manifest with `VERSION`, the shared Python requirement, the server console entry point, and the runtime dependencies from the member manifests. Exclude dependencies satisfied by modules inside the wheel, retain requirement constraints and platform markers, and preserve the optional Apple Foundation Models extra. Keep `llama-cpp-python` a standard required dependency. Stage generated assets and package data, including hidden directories used by built-in Skill discovery. Validate the staged wheel name, metadata, required resources and absence of workspace-only dependency references before exposing it as build output.

Publishing the four existing wheels to an index would preserve separate distribution metadata, but would make installing the downloaded server wheel depend on a separate publication step for the other Aodev packages. A single release distribution satisfies the download requirement using standard installer dependency resolution.

### Resolve packaged static files at startup

Place the built assets inside `aodev_server`. When a regular serve invocation has no explicit web directory and the packaged index exists, use that directory as the effective runtime default. Resolve the default from the installed module so it is independent of the working directory. Pass it through the existing static hosting path, which already handles `/web-config.js`, static confinement and the UI's Content Security Policy. Keep the inferred path out of managed TOML. Explicit CLI, environment and file settings retain their current precedence and validation. A checkout lacking packaged assets keeps its current startup behavior.

### Verify once-built bytes before publishing

Add `.github/workflows/release-wheel.yml`. Trigger a release with a pushed `v<version>` tag and use manual dispatch for build verification. Check the tag against `VERSION` before a tagged build. Build the wheel once and share it with both verification jobs through a workflow artifact. Each verification job installs it with dependencies into a clean environment using the repository-pinned Python version. Start the installed command on loopback with a temporary data directory, assert that the packaged index and an asset are served, and complete a stub turn over the HTTP API. Use bounded readiness waits and terminate the server when the check ends.

The dependency installation step includes `llama-cpp-python`. The application smoke test uses `stub` and requires no GGUF model, separate llama.cpp test or Metal check. On tag pushes, a release job downloads the same wheel and attaches it to the release only after both verification jobs pass. Limit release-writing permissions to that job. Manual dispatch retains a verified workflow artifact without publishing a release.

## Risks / Trade-offs

- A compatible third-party wheel or build toolchain is still needed when the installer resolves native dependencies. The clean install catches dependency resolution failures on the release runners. The installation guide points to the existing Apple Silicon wheel index and Metal build instructions.
- Runtime resources can be dropped accidentally during staging. Check the wheel payload and exercise the installed CLI and HTTP server from outside the checkout.
- The checked-in package manifests and `VERSION` remain the source of truth. Deriving the staging metadata avoids a second copy of the product version and dependency list.

## Migration Plan

Release through the version tag once both install checks pass. Users install into a Python environment and keep their existing data directory when upgrading. The packaging change requires no data migration.
