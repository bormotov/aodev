# Design

## Context

The regular Python server registers Exa in `aodev_server.integrations.BUILTIN_INTEGRATIONS`. A definition supplies the catalog identity, default endpoint and a tool factory. `IntegrationService` stores endpoint and Skill settings, keeps credentials encrypted and bound to the provider ID and endpoint origin, and snapshots contributions at turn start. The System tab and agent editor consume catalog data from the existing API. The conformance profile supplies a deterministic integration through separate wiring.

## Goals / Non-Goals

The design gives Tavily the same connection and turn lifecycle as Exa and keeps the provider's HTTP protocol inside the server adapter. The initial surface covers Search, Extract and Research through ordinary tool results. Crawl, Map, keyless access, and separate CLI or MCP setup are outside this change.

## Decisions

### Register Tavily in the existing integration catalog

Add an `IntegrationDefinition` for `tavily`, displayed as **Tavily**, with the default endpoint `https://api.tavily.com`. Register local names `search`, `extract` and `research` for the corresponding `tavily_*` model-visible tools. Use the shared integration setting, credential, authorship, and Skill loading paths. This avoids a provider-specific settings page or a second credential store. `ready` retains its existing meaning: a stored key is locally usable. The first tool call checks whether the provider accepts it. [Tavily authentication](https://docs.tavily.com/documentation/api-headers)

### Use the existing async HTTP stack for the provider protocol

Add `aodev_server/tavily.py` using `httpx`, following Exa's bounded response reads and sanitized error reporting. The provider calls use JSON and Bearer authentication, so adding an SDK would duplicate functionality the server already has. Keep the provider-specific payload and response mapping in this adapter. Use 5-second connect and 15-second I/O timeouts, a 2 MiB decoded response limit, disabled redirects and disabled environment proxies. Search and Extract each send one request. Propagate turn cancellation and reuse the existing server error reporting boundary with fixed error text and numeric status where available.

### Keep the model-facing interface small

- Search sends `query`, `max_results`, and explicit basic depth, with automatic parameter selection, generated answers and full page content disabled. Maps Tavily `title`, `url` and `content` to source entries in `results`. Bounds titles to 1,000 characters, URLs to 2,048 and snippets to 4,000. Basic depth keeps usage predictable. [Tavily Search](https://docs.tavily.com/documentation/api-reference/endpoint/search)
- Extract sends `urls` with basic depth and plain-text format. Validate absolute HTTP(S) URLs with a hostname and without embedded credentials or whitespace. Send them in the JSON body to the configured Tavily endpoint. Map successful `raw_content` to `text`, bounded to 20,000 characters per page. Return `results` and `failed_results`, each capped at the number of requested URLs. Use source URLs returned by Tavily, which can differ from the exact input spelling, and use fixed messages for failed URLs. Treat all-URL failures in HTTP 200 as batch results. This keeps partial success usable and prevents raw upstream error messages from entering model context. [Tavily Extract](https://docs.tavily.com/documentation/api-reference/endpoint/extract)
- Shape responses from allowlisted fields and redact the configured key if echoed in returned data. Treat malformed response envelopes as provider failures. Use safe categories for rejected credentials or requests, rate and usage limits, temporary unavailability, and invalid responses. In particular, handle HTTP 429, 432 and 433 without retries that could use more credits.

### Wait for Research within the invoking turn

Accept only `input`, a nonblank research question of up to 4,000 characters. Send it once to `POST /research` with `stream: false`, `model: auto`, `output_length: short` and numbered citations. Validate the returned request ID and treat it as one URL path segment under the configured endpoint. Poll `GET /research/{request_id}` every five seconds while Tavily reports HTTP 202. Apply one five-minute deadline to submission, polling and response handling. HTTP 200 with a completed status produces the result. A failed status, invalid response, HTTP failure or expired deadline ends the call with a safe diagnostic. Propagate turn cancellation and stop polling. The deadline and cancellation stop local work. The provider task may continue remotely.

Return report `content` capped at 20,000 characters, a truncation indicator, and up to 50 sources with bounded URLs and available titles in provider order. Keeping the wait inside the invoking turn lets the agent use the report through the existing tool-result path and avoids a separate job API or streaming protocol. [Create Research Task](https://docs.tavily.com/documentation/api-reference/endpoint/research) · [Get Research Task Status](https://docs.tavily.com/documentation/api-reference/endpoint/research-get)

### Publish a sample Skill for the existing editor

Add `docs/skills/tavily-research.md` alongside the Exa sample and link it from `docs/integrations.md`. Explain when to use Research for synthesis across sources, Search for finding sources and Extract for reading known pages. The operator saves or attaches a managed Skill through the existing workflow. Optional attachment preserves operator control over the instructions and lets them use the tools without installing a template.

## Risks / Trade-offs

- Provider-generated excerpts and extracted pages can contain misleading or instruction-like text. The Skill tells agents to treat it as source material, verify claims and cite the originating URL.
- A configured key can expire or exhaust its allowance after a turn captures it. Surface the safe call failure and use updated settings on the next turn.
- Batches can return large pages. The transport limit bounds resource use and per-item limits preserve room for multiple sources in the tool result.
- Research can keep the turn open longer than Search or Extract. The overall deadline bounds the wait, and avoiding automatic resubmission prevents duplicate tasks on a slow response.

## Migration Plan

Deploy the updated Python server. Tavily appears in the catalog immediately and an operator configures the connection and selects it for an agent. Existing databases and their credential files can be reused. Before a planned downgrade, remove Tavily from affected agent selections and clear its key if continued retention is undesirable. No database restore is required.
