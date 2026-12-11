# Python Wheel Release Delta

## Purpose

Distribute the single-host Aodev application as one downloadable Python wheel and publish the verified artifact in GitHub Releases.

## ADDED Requirements

### Requirement: One installable Aodev wheel

The release build SHALL produce one `aodev-<version>-py3-none-any.whl` from the canonical product version. It SHALL contain the server, core, inference and store modules, the production WebUI and built-in application resources. The wheel SHALL expose the `aodev` console command and declare third-party runtime dependencies, including `llama-cpp-python` as required.

#### Scenario: Install a downloaded release

- **WHEN** a user installs the wheel into a clean, supported Python environment with access to compatible third-party dependencies
- **THEN** the installer resolves the declared dependencies and provides the `aodev` command
- **AND** starting Aodev requires no separately installed Aodev components, checkout or frontend build tools

#### Scenario: Inspect the release artifact

- **WHEN** the release build succeeds
- **THEN** it emits one wheel whose filename and metadata match `VERSION`
- **AND** the wheel contains the production WebUI, built-in documentation corpus, built-in Skills and other runtime package data

### Requirement: Verify the installed release wheel

GitHub Actions SHALL install the same built wheel in clean Python environments on Linux x86_64 and macOS ARM64. The checks SHALL run the installed distribution outside the source checkout using Aodev's stub backend.

#### Scenario: Run the installed application

- **WHEN** a workflow runner installs the release wheel through a standard Python package installer
- **THEN** `aodev serve` starts from an external working directory and serves the packaged UI and a referenced frontend asset
- **AND** the HTTP API completes a chat turn through the stub backend without model files or inference credentials

### Requirement: Publish the verified wheel for a version tag

On a pushed `v<version>` tag that matches `VERSION`, GitHub Actions SHALL publish the same wheel that passed the installation checks as a GitHub Release asset.

#### Scenario: Publish a verified release

- **WHEN** the tag matches the canonical version and all wheel checks pass
- **THEN** users can download the verified wheel directly from the GitHub Release

#### Scenario: Block publication on invalid version or failed checks

- **WHEN** the tag differs from the canonical version or a required build or verification job fails
- **THEN** the workflow fails and does not publish a wheel

#### Scenario: Run verification manually

- **WHEN** the workflow is started manually
- **THEN** it builds and verifies the release wheel and makes it available as a workflow artifact after verification
- **AND** it does not publish a GitHub Release
