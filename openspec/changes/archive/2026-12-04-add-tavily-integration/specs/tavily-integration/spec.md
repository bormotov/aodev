# Tavily Integration Spec Delta

## Purpose

Lets agents discover web sources, read known pages and request cited research reports through Tavily using an operator-managed connection.

## ADDED Requirements

### Requirement: Operators configure Tavily through the integrations catalog

The regular server SHALL expose Tavily as a built-in integration with ID `tavily` and default endpoint `https://api.tavily.com`. Tavily SHALL use the catalog's existing write-only API key and optional managed Skill behavior.

#### Scenario: Tavily is available to configure

- **WHEN** an operator opens the integrations catalog on a regular server before configuring Tavily
- **THEN** Tavily appears with the default endpoint, no attached Skill and a status indicating that it needs an API key

#### Scenario: An operator configures and selects Tavily

- **WHEN** an operator saves a Tavily API key and Markdown instructions, selects Tavily for an agent and reloads the settings
- **THEN** the catalog and agent editor show the saved instructions, key presence and selection without returning the key
- **AND** the same agent can select Exa independently

#### Scenario: A selected connection contributes to a turn

- **WHEN** a tool-capable turn starts for an agent that selects Tavily and has usable Tavily credentials
- **THEN** the turn exposes `tavily_search`, `tavily_extract`, `tavily_research` and any effective linked Skill through the on-demand Skill loader
- **AND** a subsequent turn with an unselected or unready Tavily connection or a backend without tool support receives no Tavily contribution

### Requirement: Tavily searches for web sources

`tavily_search` SHALL accept a nonblank query of at most 2,000 characters and an optional integer limit from 1 to 10, defaulting to 5. It SHALL call Tavily `POST /search` and return up to the requested limit of sources with their URLs, available titles and bounded excerpts.

#### Scenario: An agent searches without a limit

- **WHEN** the agent calls `tavily_search` with a valid query and no limit
- **THEN** the server sends the query and `max_results: 5` and returns up to five source results with available excerpts from Tavily's `content` field

#### Scenario: A search has no matches

- **WHEN** Tavily returns a successful response with an empty results array
- **THEN** the tool returns an empty results array

### Requirement: Tavily extracts text from known URLs

`tavily_extract` SHALL accept an array of 1 to 10 absolute HTTP(S) URLs of at most 2,048 characters each. It SHALL call Tavily `POST /extract` and return bounded page text with source URLs. It SHALL report per-URL failures with safe messages while preserving successful pages.

#### Scenario: Extraction succeeds for part of a batch

- **WHEN** Tavily returns HTTP 200 with successful pages in `results` and failed URLs in `failed_results`
- **THEN** the tool returns both the successful pages with text from `raw_content` and the failed URLs with safe errors

#### Scenario: Every URL fails extraction

- **WHEN** Tavily returns HTTP 200 with an empty `results` array and per-URL failures
- **THEN** the tool returns an empty successful result array and the failed URLs with safe errors

### Requirement: Tavily produces cited research reports

`tavily_research` SHALL accept a nonblank research question of at most 4,000 characters. It SHALL submit one Tavily Research task and check its status within the same tool call for up to five minutes, including submission. On completion it SHALL return the bounded report and source URLs with available titles.

#### Scenario: A research task completes after polling

- **WHEN** the agent invokes `tavily_research` and Tavily queues the task, reports it still running and then returns a completed report
- **THEN** the tool makes one submission, polls the returned request ID and delivers the report and sources as the result of that invocation

#### Scenario: A research task fails or exceeds the deadline

- **WHEN** Tavily reports a failed task or the deadline expires before a completed report is available
- **THEN** the tool stops polling and reports a sanitized tool failure without automatically submitting a replacement task

#### Scenario: The turn is cancelled during research

- **WHEN** the agent turn is cancelled during submission or polling
- **THEN** the server stops waiting and makes no further status requests or submissions for that invocation

### Requirement: Tavily requests are bounded and keep credentials private

The server SHALL validate tool arguments before making requests, authenticate with a server-side Bearer header, enforce timeouts and response size limits, and disable redirects. Tool errors SHALL use safe diagnostics. Keys, request headers and raw upstream error bodies SHALL be absent from results, events and logs.

#### Scenario: Tool arguments fail validation

- **WHEN** an agent submits an invalid limit, an unknown argument or an invalid extraction URL
- **THEN** the tool returns an argument error without contacting Tavily

#### Scenario: Tavily rejects or cannot complete a request

- **WHEN** the provider rejects the request or key, applies a rate or usage limit, times out, redirects, or returns an invalid or oversized response
- **THEN** the turn receives a sanitized failure through the ordinary tool execution path

### Requirement: Tavily provides a sample managed Skill

The project SHALL provide sample Markdown that teaches when to use `tavily_search`, `tavily_extract` and `tavily_research`, how to handle missing page content and how to cite source URLs from search results and research reports. The sample SHALL require only tools contributed by Tavily.

#### Scenario: An operator saves the sample

- **WHEN** the operator saves the sample in Tavily's Markdown editor and a tool-capable agent selects that ready connection
- **THEN** the agent can load the saved instructions on demand
