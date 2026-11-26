# Proposal

## Why

Developer-authored Skills need to ship and evolve with the application while user-authored Skills remain in the managed database. This gives future guidance, such as instructions for using memory, an application-owned home.

## What Changes

- Add configured, read-only built-in Skill sources using the existing Markdown layouts and discovery conventions.
- Consult built-in definitions after eligible project, workspace, and managed global definitions when resolving attached Skills by name.
- Show built-in definitions in the Skill catalogs and agent settings with a distinct origin. Allow explicit attachment through the existing ordered Skill reference list.
- Read the installed application content on the next launch after an update. Preserve user-authored Skills and overrides through the update.
- Specific Skill content, installers, packaging, update procedures, and moving user Skills out of the database are outside this change.

## Capabilities

### New Capabilities

### Modified Capabilities

- `skills` gains a configured source, a fourth origin, and resolution and reference rules.
- `skill-context` admits application-owned definitions independently of the active workspace or project.
- `agents` allows built-in attachments for global and workspace-bound agents.
- `http-api-contract` exposes built-in metadata and qualified attachments through existing operations.
- `webui` identifies built-in Skills in the Skills browser and Agent picker and displays their read-only status in the browser.

## Impact

- Python configuration, Skill discovery, turn composition, attachment validation, and persistence.
- OpenAPI and generated models, HTTP conformance checks, and WebUI browsing and selection.
