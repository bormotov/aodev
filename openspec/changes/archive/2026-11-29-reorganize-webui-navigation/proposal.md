# Proposal

## Why

Integrations is currently a top-level destination even though operators use it to configure server connections. Group it with the other System settings and put Agents first in primary navigation.

## What Changes

- Order the available primary links as Agents, Skills, Projects.
- Move Integrations into System immediately after Backends and before Memory when Memory is available.
- Give the tab a canonical URL of `#/system#integrations` and route existing Integrations bookmarks to it.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui-shell` — primary navigation order and Integrations bookmark compatibility.
- `webui` — System tab order and capability gating.
- `integrations` — location of the existing settings editor.

## Impact

The change affects the WebUI shell, hash routing, System tabs, and operator instructions. It uses the existing Integrations API and agent editor.
