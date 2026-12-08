# Proposal

## Why

Agents can read the web through Exa and Tavily, but they cannot inspect or update the team's product work in Linear. Adding Linear as a built-in integration lets an agent find issues and projects, read discussions, and file or update work without shell commands, copied API keys, or a separate MCP client.

## What Changes

- Add **Linear** to **System → Integrations** with the default endpoint `https://api.linear.app`, a write-only personal API key, and the existing optional managed Skill editor.
- Let operators select Linear for an agent. A ready selection contributes read tools for teams, users, issues, comments, and projects, plus write tools for creating issues, updating issues, and adding comments.
- Ship a built-in `using-linear` Skill that is offered on demand to tool-capable turns whenever Linear tools are available. No operator attachment or saved managed Skill is required. A same-name direct Skill keeps precedence.
- Keep the model-facing surface bounded and safe: strict arguments, server-side authentication, capped results and pagination, sanitized GraphQL and HTTP failures, and no automatic retries of mutations.
- Document Linear setup, key permissions, tools, the built-in guide, and write safety in `docs/integrations.md`.

## Capabilities

### New Capabilities

- `linear-integration`: Linear catalog setup, read and write tools, bounded and private GraphQL calls, and the automatically offered `using-linear` guide.

### Modified Capabilities

## Impact

The Python server adds a provider adapter, catalog entry, built-in Skill package, and automatic guide eligibility during turn composition. The existing Integrations API, encrypted credential store, Skill editor, agent selector, and WebUI catalog drive configuration without new API or WebUI behavior. No OpenAPI schema change or database migration is needed. Tests cover the adapter, catalog, turn contributions, guide precedence, and credential privacy.
