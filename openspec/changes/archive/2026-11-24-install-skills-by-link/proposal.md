# Proposal

## Why

Installing a published Skill currently means copying its instructions and supporting files by hand. A link-based install lets users review what they are bringing into the system and record the exact source revision in the same flow.

## What Changes

- Accept a public GitHub repository, folder, or Skill Markdown file link. Install one Skill at a time into the system store or the active workspace directory.
- Preview the name, description, body, source commit, and files to write before asking for confirmation. Include referenced text files and warn about skipped files, including scripts and binaries.
- Report a name conflict in the selected destination and let the user explicitly replace the existing Skill or cancel. Keep the source link and commit with the installed Skill.
- Expose the workflow through authenticated HTTP operations and the Skills screen. Make successful installs available through the existing managed or workspace Skill selection flow.
- Catalog browsing and search, automatic updates, project directory installs, execution of Skill files, and trust settings are out of scope.

## Capabilities

### New Capabilities

- `skill-installation` defines source resolution, file eligibility, preview and confirmation, and destination and replacement rules.

### Modified Capabilities

- `skills` permits imported text companions and provenance and makes confirmed workspace installs visible in the disk catalog.
- `http-api-contract` defines install operations, capability and target discovery, and optional provenance in Skill responses.
- `webui` adds the installation flow and displays its outcome on the Skills screen.

## Impact

- Additive v1 OpenAPI operations and schemas, generated server and web types, and HTTP conformance cases.
- Python server GitHub fetch and install service, managed Skill storage migration, and workspace package publication and catalog integration.
- Skills screen and existing Skill query caches used by the agent attachment picker.
