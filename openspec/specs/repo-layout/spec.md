# repo-layout Specification

## Purpose

Defines durable repository conventions that keep the word "tool" unambiguous: agent tools are the
only "tools", Python development tooling is "devtools", and the old names cannot quietly return.

## Requirements

### Requirement: Python development tooling is named devtools

The repository SHALL keep its Python development tooling in the top-level `devtools/` directory as
the workspace member `aodev-devtools`, importable as `aodev_devtools` and exposed as the
`aodev-devtools` console script. No compatibility alias for the former directory, distribution,
import package or command name SHALL be provided.

#### Scenario: Workspace exposes devtools only

- **WHEN** the uv workspace and the synced environment are inspected
- **THEN** they contain a member named `aodev-devtools` whose source is `devtools/`
- **AND** they contain no member or installed package named `aodev-tools`

#### Scenario: Dev tooling command still works

- **WHEN** `uv run aodev-devtools --help` runs after a fresh sync
- **THEN** it exits successfully and lists the existing subcommands
- **AND** `just api-lint` still runs the contract checks with unchanged behaviour and output

#### Scenario: Former command is gone

- **WHEN** `uv run aodev-tools` is invoked
- **THEN** the environment reports that no such command exists

### Requirement: Tool means an agent tool

Repository documentation and code SHALL use "tool" only for the agent-tool domain concept: a function
the model can call. Python development tooling SHALL be called "devtools". Rust-specific tooling
SHALL remain under `rs/xtask` and SHALL NOT be moved into `devtools/`.

#### Scenario: Terminology rule is documented

- **WHEN** a contributor or agent reads the repository guidance
- **THEN** it states that "tool" means an agent tool and development tooling is "devtools"
- **AND** it names `devtools/` for Python dev tooling and `rs/xtask` for Rust-specific tooling

#### Scenario: Agent tools are untouched

- **WHEN** `uv run aodev --help` runs
- **THEN** it lists only product commands and no development-tooling commands
- **AND** the agent-tool interface and its API representation remain unchanged

### Requirement: Legacy dev-tooling names do not reappear

A guard check SHALL fail when a tracked file outside an explicit allowlist contains `aodev-tools`,
`aodev_tools`, or a reference to the repository-root `tools/` directory. The directory pattern MUST
be anchored so that agent-tool paths such as `aodev_core/tools/` or `tools.py` do not match. The
allowlist SHALL cover archived OpenSpec changes and this change's own planning text.

#### Scenario: Clean tree passes

- **WHEN** the guard check runs against a tree with no legacy dev-tooling names
- **THEN** it passes

#### Scenario: Reintroduced name fails

- **WHEN** a tracked file outside the allowlist contains `aodev_tools` or a root `tools/` path
- **THEN** the guard check fails and names the offending file

#### Scenario: Agent-tool paths are not flagged

- **WHEN** a tracked file references `aodev_core/tools.py` or `aodev_core/tools/`
- **THEN** the guard check does not flag it

#### Scenario: Historical records are allowed

- **WHEN** the only matches are inside archived OpenSpec changes or this change's planning text
- **THEN** the guard check passes
