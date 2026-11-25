# Design

## Context

`System.tsx` renders service information and startup source history on the first tab. Its inventory also includes a separate block for the startup configuration file. The configuration editor loads a snapshot with effective running values and any staged changes.

## Goals / Non-Goals

**Goals:**
- Present the running settings and service inventory together on the default System tab.
- Use the configuration snapshot for the overview and the existing configuration management tabs.

**Non-Goals:**
- Changes to HTTP contracts, startup precedence, or routing.

## Decisions

- Remove the inventory configuration file block, including its filename, source and text. Keep the storage, memory and tool information, backend checks, connection information and separate startup source summary.
- Reuse the capability-gated snapshot from `GET /v1/system/config`. On the first tab, group effective running values by configuration section and identify backend options by backend ID. Render values as text with the API's masking intact. Keep staged values and editing controls in the management tabs.
- Keep building the management tabs from the same snapshot. Server, Workspace, Backends, Disk_skills, Logging, Storage and other sections retain their existing editors, source badges, pending and override indicators, and save flow. Refresh reloads the supported data and retains the selected tab when available.

## Risks / Trade-offs

- [A staged value can differ from the running value] → The overview always reads the effective value from the server snapshot. A staged save followed by a refresh does not make the staged value appear active before restart.

## Migration Plan

No backend or data migration is required. Deploy the updated WebUI bundle. Rollback by restoring the prior bundle; configuration APIs and stored settings remain unchanged.
