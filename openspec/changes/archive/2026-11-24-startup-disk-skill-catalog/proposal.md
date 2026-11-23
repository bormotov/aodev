# Proposal

## Why

Disk Skills are discovered in the active turn context, so operators have no startup record of which configured locations were checked. The Skills screen currently shows managed records only, leaving users without a way to see the disk definitions available for discovery.

## What Changes

- After resolving startup configuration, the regular server scans the existing workspace root and any additional workspace and project roots explicitly configured for the disk Skill catalog.
- Log one startup result per Skill source location, including empty, missing and unavailable locations. Continue logging each valid candidate using the existing discovery record.
- Expose discovered definitions through a capability-gated, authenticated read-only catalog. Show them in a separate Skills screen section with their scope, source and a Read-only label.
- Continue resolving attached names live for each turn using the active project, active workspace and managed global definitions in that order.

## Capabilities

### New Capabilities

### Modified Capabilities

- `skills` covers startup root selection, discovery and logs alongside live turn discovery.
- `http-api-contract` adds an optional read-only disk Skill catalog to v1.
- `webui` adds a separate read-only catalog section to the Skills screen.

## Impact

Python server startup, layered TOML configuration, disk discovery, and the authenticated HTTP application are affected. The OpenAPI contract, generated API types, conformance coverage, and the Skills screen gain catalog support. The catalog uses an in-memory startup snapshot and requires no database migration.
