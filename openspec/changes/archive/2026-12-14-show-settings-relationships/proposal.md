# Proposal

## Why

Operators editing a shared resource have to inspect other settings individually to find who depends on it. Delegation adds another place where a change to one agent affects other agents.

## What Changes

- Show configured parents on an executor agent, and selecting agents on backends and integrations.
- Show directly attached agents and referencing integrations separately on managed Skills.
- Show member sessions and project Skills separately on projects.
- Use one compact read-only list with a count per relationship. Preserve existing controls and affected-chat summaries.
- Document both sides of configurable relationships and direct membership in the UI guidelines and maintain a relationship map with the WebUI reference.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui` — Display direct incoming relationships in settings for saved resources.

## Impact

WebUI settings, shared presentation, tests, UI guidelines, WebUI reference and contributor instructions. Existing HTTP reads cover the planned scope. No new dependencies, persistence or API changes are expected.
