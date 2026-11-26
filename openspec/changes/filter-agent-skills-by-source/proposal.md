# Proposal

## Why

The Agent form lists eligible Skills from several sources together. When names recur across sources or the catalog spans several pages, users need a quick way to narrow the list while editing attachments.

## What Changes

- Add compact source controls above the Skills list in Agent create and edit forms, in this order: All, Built-in, System, Workspace, Project.
- Open each form with every eligible source visible. Source controls can be combined, and All clears those selections.
- Use System for managed global Skills and Workspace for all eligible workspace-origin Skills. Project covers project-origin Skills.
- Keep draft attachments and their order while users change filters or load more results.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains source filtering in the Agent Skill attachment picker.

## Impact

The change affects the Agent form, shared UI strings and styles, and Agent form tests. It uses the existing Skill catalogs and attachment fields.
