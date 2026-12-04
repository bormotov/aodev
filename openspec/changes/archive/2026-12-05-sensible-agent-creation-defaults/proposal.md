# Proposal

## Why

Creating an agent repeatedly requires selecting the same Skills and integrations. Preselecting common choices lets users review the draft and remove what they do not want before saving.

## What Changes

- Preselect Built-in and System Skills and all catalog integrations in the create form, including integrations that still need configuration.
- When the user selects Workspace scope, also preselect eligible Skills from that workspace and its projects. Recalculate those automatic selections when the scope changes and remember manual selections and exclusions for the lifetime of the draft.
- Preselect every memory tool and enable system information tools in new drafts when the server advertises those capabilities.
- Add Select all and Clear controls to the Skills and Integrations lists in create and edit. The controls act on their list independently of the Skill source filters.
- Open existing agents with their saved selections and apply defaults only to new drafts.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` covers Skill defaults, workspace changes, and bulk attachment selection.
- `integrations` covers integration defaults and bulk selection in the agent form.

## Impact

The change uses the WebUI agent form, its existing catalog queries and agent write fields. The Agent API, storage, attachment eligibility, integration readiness checks, and turn-time resolution retain their current behavior. Change proposal settings retain their current opt-in; new drafts enable memory tools and system information tools when the server advertises them. Existing agents keep their saved values. The form keeps its existing layout and scope choices.
