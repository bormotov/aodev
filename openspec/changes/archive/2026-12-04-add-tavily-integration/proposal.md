# Proposal

## Why

Agents currently use Exa to find web sources and read known pages. Tavily adds another provider for those steps and can produce a cited report for questions that need synthesis across sources.

## What Changes

- Add Tavily to **System → Integrations** with its default HTTPS endpoint, a write-only API key and an optional managed Skill editable in place.
- Let operators select Tavily for an agent, independently or alongside Exa. A ready selection contributes `tavily_search`, `tavily_extract` and `tavily_research` to tool-capable turns.
- Use Research to generate a report with source URLs in the same agent turn, with a bounded wait for the provider's task to finish. [Create Research Task](https://docs.tavily.com/documentation/api-reference/endpoint/research) · [Get Research Task Status](https://docs.tavily.com/documentation/api-reference/endpoint/research-get)
- Provide a sample Markdown Skill that explains when to search, read selected pages or request a cited report. Operators can paste the sample into the integration editor.

## Capabilities

### New Capabilities

- `tavily-integration` covers Tavily authentication, bounded Search, Extract and Research tools, and the sample managed Skill.

### Modified Capabilities

## Impact

The Python server adds a provider adapter and a catalog entry. The existing Integrations API, credential storage, Skill editor and agent selector supply the configuration flow. No OpenAPI schema change or database migration is needed. Tests will cover the provider adapter and the regular server path with mocked Tavily responses.
