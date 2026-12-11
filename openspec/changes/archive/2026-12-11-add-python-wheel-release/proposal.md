# Proposal

## Why

Users with Python installed need a single downloadable Aodev package that includes the WebUI and can be installed with standard Python tooling. The repository already builds Python components and web assets separately, but it has no end-user wheel or GitHub Actions release workflow.

## What Changes

- Build one versioned Aodev wheel containing the four Python runtime components, built-in resources and the production WebUI. Keep the existing workspace layout for development.
- Install third-party dependencies through the user's package installer. Keep `llama-cpp-python` required in the standard installation.
- Serve the packaged WebUI by default from an installed release and retain the existing configuration overrides.
- Add a GitHub Actions workflow that verifies the installed wheel on Linux x86_64 and macOS ARM64 and publishes that same file to GitHub Releases for a matching version tag.

## Capabilities

### New Capabilities

- `python-wheel-release` describes the downloadable wheel, its installation and its GitHub Actions verification and publication.

### Modified Capabilities

- `http-api-server` uses a packaged WebUI as the default static directory when present.

## Impact

The release build uses the Python and WebUI build tooling, the canonical `VERSION`, application package resources and a new GitHub Actions workflow. The HTTP API contract and Rust implementation are outside this change's scope.
