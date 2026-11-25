# Exa Integration Spec Delta

## Purpose

Lets enabled agents find web sources and read pages at known URLs through the Exa HTTP API.

## ADDED Requirements

### Requirement: Exa exposes search and page contents tools

The built-in Exa integration SHALL default to `https://api.exa.ai` and authenticate server-side with the configured API key. It SHALL provide `exa_search` for discovering sources and `exa_contents` for reading known URLs.

#### Scenario: The agent searches the web

- **WHEN** the agent calls `exa_search` with a query and an optional result limit
- **THEN** the adapter calls Exa `POST /search` and returns bounded results with titles, URLs, and available highlights

#### Scenario: The agent reads known URLs

- **WHEN** the agent calls `exa_contents` with a list of HTTP(S) URLs
- **THEN** the adapter calls Exa `POST /contents` and returns bounded page text with source URLs
- **AND** it reports per-URL failures without discarding successful pages

### Requirement: Exa calls have bounded results and safe failures

Exa tools SHALL validate their arguments, apply request timeouts and result limits, and report provider failures through the ordinary tool execution path with sanitized details.

#### Scenario: The provider rejects the key or limits the request

- **WHEN** Exa responds with an authentication or rate-limit error
- **THEN** the tool reports a safe diagnostic without returning the key, headers, or upstream error body

#### Scenario: The provider accepts a search and returns no results

- **WHEN** Exa returns a successful empty search result
- **THEN** the tool returns an empty result collection

### Requirement: Exa provides a sample Skill for available tools

The project SHALL provide sample managed Skill text that teaches agents when to use `exa_search`, when to use `exa_contents`, and how to cite source URLs. The sample SHALL require only tools contributed by Exa.

#### Scenario: The operator saves the example instructions

- **WHEN** an operator pastes the sample into the Markdown editor in Exa settings and saves
- **THEN** an agent with a ready Exa selection can load instructions for searching, reading known pages, and citing their URLs
