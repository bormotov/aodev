# Proposal

## Why

System information tools let agents inspect AoDev. Beginners also need short, task-oriented guidance that explains how the entities fit together and which page or setting to change to get a particular outcome.

## What Changes

- Bundle five compact built-in Skills covering system organization, Agents and Skills, projects and workspaces, memory, and integrations and capabilities. Each description states when to load the guide. Each body explains relationships and concrete configuration steps and directs the model to the system information tools for current state and reference data.
- Offer the guides on demand in regular HTTP turns with callable system information tools. They become available on clean installs and upgrades using the default built-in root without a saved attachment.
- Add a test that checks the guides' setting, section, and tool references against the sources that define them. Keep 12 beginner scenarios and run them on the smallest available supported model that can complete a tool round trip.
- Agent-driven configuration changes, rules derived from observed user behavior, and user-facing documentation outside the Skills are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agent-system-information` gains built-in on-demand guidance for eligible turns and verification of guide references and beginner answers.

## Impact

The Python server's installed Skill content, HTTP turn composition, and tests change. The existing Agent opt-in, built-in roots, Skill loader, WebUI controls, and read-only tool suite supply the configuration and runtime surfaces. The change requires no HTTP contract or database migration.
